"""Read-only producer-manifest audit. A ready status is never verification."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import csv
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

from affine import Affine
import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import array_bounds

from .grid import ROOT, check_alignment, fingerprint, load_contract

SCHEMA = {
    'stack': (['blue', 'green', 'red', 'nir', 'swir1', 'swir2', 'lst_k'], 'float32', -9999),
    'qa': (['n_opt', 'n_temp'], 'uint16', None),
    'lulc': (['class_id'], 'uint8', 0),
    'env': (['lst_c', 'ndvi', 'ndbi', 'ndwi'], 'float32', -9999),
}
VERIFIED = 'Verified and compatible'
INCOMPATIBLE = 'Verified but incompatible'
UNVERIFIED = 'Declared ready but inaccessible/unverified'
MISSING = 'Pending or missing'


def records(path):
    with Path(path).open(newline='') as source:
        rows = list(csv.DictReader(source))
    required = {'product', 'year', 'scope', 'version', 'grid_id', 'crs', 'band_order',
                'units', 'nodata', 'valid_fraction', 'asset_uri', 'file_uri',
                'relative_path', 'commit', 'status'}
    if not rows or not required <= rows[0].keys():
        raise ValueError(f'{path}: missing required manifest columns or empty manifest')
    keys = [tuple(r[k] for k in ('product', 'year', 'scope', 'version')) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError(f'{path}: duplicate delivery keys')
    return rows


def local_candidates(row, data_dir):
    """Portable GIS_DATA_DIR path first; publisher file URI is a fallback."""
    paths = []
    relative = row['relative_path']
    if relative and relative != 'PENDING':
        rel = Path(relative)
        if rel.is_absolute() or '..' in rel.parts:
            raise ValueError('Manifest relative_path must stay inside GIS_DATA_DIR')
        paths.append(Path(data_dir)/rel)
    uri = urlsplit(row['file_uri'])
    if uri.scheme == 'file' and not uri.netloc:
        paths.append(Path(unquote(uri.path)))
    return list(dict.fromkeys(paths))


def expected_window(row, config):
    if row['scope'] == 'final':
        return {}
    if row['scope'] == 'pilot':
        p = config['pilot_grid']
        return dict(row=p['row_offset'], col=p['col_offset'], height=p['height'], width=p['width'])
    raise ValueError(f"Unsupported scope {row['scope']}")


def check_claims(row, grid, config):
    expected_id = grid.source_grid_id if row['scope'] == 'final' else config['pilot_grid']['grid_id']
    errors = []
    if row['grid_id'] != expected_id:
        errors.append(f"manifest grid_id {row['grid_id']} != {expected_id}")
    if row['crs'] != grid.crs:
        errors.append(f"manifest CRS {row['crs']} != {grid.crs}")
    names, _, nodata = SCHEMA[row['product']]
    if row['product'] != 'lulc' and row['band_order'].split(',') != names:
        errors.append('manifest band order differs from shared contract')
    if nodata is not None and row['nodata'] != str(nodata):
        errors.append(f"manifest nodata {row['nodata']} != {nodata}")
    return errors


def inspect_local(path, row, grid, config):
    names, dtype, nodata = SCHEMA[row['product']]
    errors = check_claims(row, grid, config)
    with rasterio.open(path) as ds:
        meta = dict(path=str(path.resolve()), sha256=fingerprint(path), crs=str(ds.crs),
                    ee_affine=list(ds.transform)[:6], gdal_geotransform=list(ds.transform.to_gdal()),
                    bounds=list(ds.bounds), width=ds.width, height=ds.height,
                    descriptions=list(ds.descriptions), dtypes=list(ds.dtypes), nodata=ds.nodata,
                    mask_flags=[[flag.name for flag in flags] for flags in ds.mask_flag_enums],
                    band_units=[ds.tags(i).get('units') for i in ds.indexes])
        try:
            check_alignment(ds, grid, **expected_window(row, config))
        except ValueError as exc:
            errors.append(str(exc))
        if ds.descriptions != tuple(names):
            errors.append(f'band descriptions/order {ds.descriptions} != {names}')
        if ds.dtypes != (dtype,)*len(names):
            errors.append(f'dtypes {ds.dtypes} != {dtype} x {len(names)}')
        if ds.nodata != nodata:
            errors.append(f'nodata {ds.nodata} != {nodata}')
        values, masks = ds.read(), ds.read_masks() != 0
        meta['nonzero_mask_pixels_by_band'] = [int(m.sum()) for m in masks]
        meta['nonfinite_unmasked_by_band'] = [int((~np.isfinite(v) & m).sum()) for v, m in zip(values, masks)]
        if any(meta['nonfinite_unmasked_by_band']):
            errors.append('Nonfinite values exposed by raster masks')
        if row['product'] == 'lulc':
            codes = np.unique(values[masks]).tolist()
            meta['class_codes'] = codes
            if not set(codes) <= {0, 1, 2, 3, 4}:
                errors.append(f'Unknown LULC codes {codes}')
    return meta, errors


def inspect_asset(ee, row, grid, config):
    """Reopen EE image metadata; TIFF nodata/masks cannot be inferred from it."""
    image = ee.Image(row['asset_uri'])
    info = image.getInfo()
    bands = info['bands']
    expected_names, dtype, _ = SCHEMA[row['product']]
    errors = check_claims(row, grid, config)
    meta = dict(asset_uri=row['asset_uri'], bands=bands,
                properties=info.get('properties', {}),
                limitation='EE band metadata verified only; local GeoTIFF nodata, masks and values not verified')
    if [b['id'] for b in bands] != expected_names:
        errors.append(f"EE band order {[b['id'] for b in bands]} != {expected_names}")
    for band in bands:
        affine = Affine(*band['crs_transform'])
        width, height = band['dimensions']
        bounds = array_bounds(height, width, affine)
        dataset = SimpleNamespace(crs=CRS.from_user_input(band['crs']), transform=affine,
                                  width=width, height=height, bounds=bounds)
        band['derived_bounds'] = list(bounds)
        band['gdal_geotransform'] = list(affine.to_gdal())
        try:
            check_alignment(dataset, grid, **expected_window(row, config))
        except ValueError as exc:
            errors.append(f"{band['id']}: {exc}")
        datatype = band['data_type']
        if dtype == 'float32' and datatype['precision'] != 'float':
            errors.append(f"{band['id']}: expected Float32, got {datatype}")
        if dtype in ('uint8', 'uint16'):
            maximum = 255 if dtype == 'uint8' else 65535
            if datatype['precision'] != 'int' or datatype.get('min') != 0 or datatype.get('max') != maximum:
                errors.append(f"{band['id']}: expected {dtype}, got {datatype}")
    # For downstream-only products, inspect masks/data in EE as well. An EE mask
    # is authoritative for an asset; it does not prove a Drive TIFF's nodata tag.
    if not errors and row['product'] in ('env','lulc'):
        region = ee.Geometry.Rectangle(config['bounds'],grid.crs,False)
        kwargs = dict(geometry=region,crs=grid.crs,crsTransform=list(grid.affine)[:6],maxPixels=1e8)
        masks = image.mask().gt(0).unmask(0,False).rename([n+'_mask_valid' for n in expected_names])
        _,_,sentinel = SCHEMA[row['product']]
        exposed = image.eq(sentinel).unmask(0,False).rename([n+'_unmasked_sentinel' for n in expected_names])
        meta['mask_and_sentinel_counts'] = masks.addBands(exposed).reduceRegion(
            ee.Reducer.sum().unweighted(),**kwargs).getInfo()
        meta['mask_semantics'] = 'Per-band EE mask > 0; masked sentinel pixels do not count as exposed'
        meta['validity_rule']='Exclude the declared nodata sentinel in addition to mask==0; EE assets have no TIFF nodata tag'
        if row['product']=='lulc':
            histogram=image.reduceRegion(ee.Reducer.frequencyHistogram().unweighted(),**kwargs).getInfo()
            meta['class_histogram']=histogram
            if not {float(k) for k in histogram.get('class_id',{})} <= {0,1,2,3,4}:
                errors.append('Unknown LULC codes in real EE raster')
        meta['limitation']='EE grid, type, band order, masks and sentinel/code checks verified; Drive GeoTIFF nodata tag/masks not reopened'
    return meta, errors


def check_dayal_provenance(root,row,local):
    """Bind the declared year/scope/version/commit to previously recorded bytes."""
    if row['scope']=='final':
        evidence=Path(root)/'results/prep/phase3'/row['version']/row['year']
        hashes_path=evidence/'validation_real.json'
    elif row['version']=='v2':
        evidence=Path(root)/('results/prep/phase2/2015' if row['year']=='2015' else 'results/prep')
        hashes_path=evidence/'checksums.json'
    else:
        return None, ['No accepted byte provenance for this rejected pilot version']
    run_path=evidence/'run.json'
    if not run_path.exists() or not hashes_path.exists():
        return None, ['Missing producer run/checksum evidence for local TIFF']
    run=json.loads(run_path.read_text()); hashes=json.loads(hashes_path.read_text())
    hashes=hashes.get('checksums',hashes)
    name=f"{row['product']}_{row['year']}.tif"
    errors=[]
    if hashes.get(name)!=local['sha256']:
        errors.append('TIFF SHA256 differs from producer release evidence')
    if run['producing_commit']!=row['commit'] or run['version']!=row['version'] or str(run.get('year','2020'))!=row['year']:
        errors.append('Declared year/version/commit disagrees with producer run')
    return dict(run_path=str(run_path),run_sha256=fingerprint(run_path),
                hashes_path=str(hashes_path),hashes_sha256=fingerprint(hashes_path),
                producing_commit=run['producing_commit'],checksum_matches=not errors),errors


def audit(root, data_dir, ee=None):
    grid, _, config = load_contract(root)
    result = []
    for owner in ('dayal', 'parth', 'navya'):
        manifest = Path(root)/f'manifests/{owner}.csv'
        if not manifest.exists():
            result.append(dict(owner=owner, category=MISSING, reason=f'{manifest} absent'))
            continue
        for row in records(manifest):
            entry = dict(owner=owner, manifest=str(manifest.resolve()),
                         manifest_sha256=fingerprint(manifest), declared=row,
                         category=UNVERIFIED if ('ready' in row['status'] or 'completed' in row['status']) else MISSING,
                         verification_level='none', errors=[], limitations=[])
            commit = row['commit']
            entry['declared_commit_exists'] = bool(commit) and subprocess.run(
                ['git', 'cat-file', '-e', commit+'^{commit}'], cwd=root,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
            try:
                candidates = local_candidates(row, data_dir)
                entry['candidate_paths'] = [str(p.resolve()) for p in candidates]
                found = next((p for p in candidates if p.is_file()), None)
                if found:
                    entry['local'], entry['errors'] = inspect_local(found, row, grid, config)
                    if owner=='dayal':
                        provenance,errors=check_dayal_provenance(root,row,entry['local'])
                        entry['local']['producer_provenance']=provenance
                        entry['errors'].extend(errors)
                    entry['category'] = INCOMPATIBLE if entry['errors'] else VERIFIED
                    entry['verification_level'] = 'local TIFF metadata, full masks and values'
                else:
                    entry['limitations'].append('No manifest-resolved local TIFF; Drive URI is a reference, not a local path')
                if ee is not None and row['asset_uri'] and row['asset_uri'] != 'PENDING':
                    try:
                        asset, errors = inspect_asset(ee, row, grid, config)
                        entry['asset'] = asset
                        entry['errors'].extend(errors)
                        entry['category'] = INCOMPATIBLE if entry['errors'] else VERIFIED
                        entry['verification_level'] += '; fresh EE metadata'
                        if not found:
                            entry['limitations'].append(asset['limitation'])
                    except Exception as exc:
                        entry['limitations'].append(f'EE reopen failed: {type(exc).__name__}: {exc}')
                if 'validation_failed' in row['status']:
                    entry['limitations'].append('Historical rejected producer version; never select for analysis')
                if owner=='parth':
                    entry['limitations'].append('Exact source-season provenance still needs owner confirmation; manifest commit is a declaration')
                if owner=='navya':
                    entry['limitations'].append('Published January-April workflow differs from Dayal January-March; 2025 uses Landsat 9 only')
            except Exception as exc:
                entry['limitations'].append(f'Local reopen failed: {type(exc).__name__}: {exc}')
            entry['reason'] = '; '.join(entry['errors'] + entry['limitations']) or 'Reopened and passed stated checks'
            result.append(entry)
    return dict(checked_at_utc=datetime.now(timezone.utc).isoformat(),
                data_dir=str(Path(data_dir).resolve()), gis_data_dir_environment=os.getenv('GIS_DATA_DIR'),
                base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
                counts=dict(Counter(r['category'] for r in result)), inputs=result)


def resolve_verified(root, data_dir, audit_path, *, owner, product, year, scope, version):
    """Explicit release key; reject stale audit/manifests, inaccessible files and failed versions."""
    manifest = Path(root)/f'manifests/{owner}.csv'
    rows = [r for r in records(manifest) if (r['product'], r['year'], r['scope'], r['version'])
            == (product, str(year), scope, version)]
    if len(rows) != 1:
        raise ValueError('Expected one exact manifest release key')
    row = rows[0]
    entries = [e for e in json.loads(Path(audit_path).read_text())['inputs']
               if e.get('owner') == owner and e.get('declared') == row]
    if (len(entries) != 1 or entries[0]['category'] != VERIFIED or 'validation_failed' in row['status']
            or entries[0]['manifest_sha256'] != fingerprint(manifest) or 'local' not in entries[0]):
        raise ValueError('No current verified local product; rerun the input audit after transferring TIFFs')
    entry = entries[0]
    path = next((p for p in local_candidates(row, data_dir) if p.is_file()), None)
    if path is None or fingerprint(path) != entry['local']['sha256']:
        raise ValueError('Product absent or changed since audit')
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--data-dir', type=Path, default=Path(os.getenv('GIS_DATA_DIR', ROOT/'GIS_DATA_DIR')))
    parser.add_argument('--output', type=Path, default=ROOT/'results/change/phase1/input_audit.json')
    parser.add_argument('--ee', action='store_true', help='Read-only EE metadata reopening under current credentials')
    args = parser.parse_args()
    ee = None
    if args.ee:
        import ee
        project = json.loads((args.root/'config/earthengine.json').read_text())['project']
        ee.Initialize(project=project)
    payload = audit(args.root, args.data_dir, ee)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2)+'\n')
    with args.output.with_suffix('.csv').open('w', newline='') as stream:
        fields = ['owner', 'product', 'year', 'scope', 'version', 'declared_status', 'category',
                  'verification_level', 'local_path', 'asset_uri', 'file_uri', 'declared_commit', 'reason']
        writer = csv.DictWriter(stream, fields, lineterminator='\n')
        writer.writeheader()
        for entry in payload['inputs']:
            row = entry.get('declared', {})
            writer.writerow(dict(owner=entry['owner'], **{k: row.get(k, '') for k in ('product','year','scope','version','asset_uri','file_uri')},
                                 declared_status=row.get('status',''), category=entry['category'],
                                 verification_level=entry.get('verification_level','none'),
                                 local_path=entry.get('local',{}).get('path',''), declared_commit=row.get('commit',''), reason=entry['reason']))
    print(json.dumps(payload['counts']))


if __name__ == '__main__':
    main()
