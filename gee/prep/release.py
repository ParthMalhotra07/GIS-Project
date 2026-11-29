"""Versioned Dayal source exports and real reopened validation using the EE Python API."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import csv
import io
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.request
from xml.etree import ElementTree as ET

import numpy as np
import tifffile

from gee.prep import shared_contract as contract

ROOT = contract.ROOT
PRODUCTS = {'stack': (contract.BANDS, ['reflectance'] * 6 + ['kelvin'], 'float32', -9999),
            'qa': (contract.QA_BANDS, ['observations', 'observations', 'boolean'], 'uint16', None)}


def save(path, value, exclusive=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x' if exclusive else 'w', encoding='utf-8') as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write('\n')


def table(path, rows):
    rows = list(rows)
    if not rows:
        raise ValueError('No rows to publish')
    with Path(path).open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def manifest_evidence(run, record, evidence):
    """Repository-relative references; scene inventory holds actual IDs and UTC dates."""
    base = evidence.relative_to(ROOT).as_posix()
    per_run = f"{base}/{run['variant']}/{run['year']}"
    fractions = {row['domain']: row['valid_fraction'] for row in record['coverage']}
    result = dict(sensor_scene_counts_json=json.dumps(run['sensors'], sort_keys=True),
                run_metadata_path=f'{per_run}/run.json', scene_inventory_path=f'{per_run}/scenes.json',
                scene_summary_path=f'{base}/scene_summary.csv', coverage_evidence_path=f'{base}/coverage.csv',
                producer_validation_path=f'{per_run}/validation_real.json',
                optical_valid_fraction=fractions['optical'], thermal_valid_fraction=fractions['thermal'],
                joint_valid_fraction=fractions['optical_thermal_joint'])
    root_cause = evidence / 'reconciliation_v2/root_cause.json'
    if root_cause.exists():
        result.update(denominator_reconciliation_path=f'{base}/reconciliation_v2/README.md',
                      denominator_cell_evidence_path=f'{base}/reconciliation_v2/cell_diagnostic.csv',
                      denominator_corrected_counts_path=f'{base}/reconciliation_v2/corrected_cell_eligibility.csv',
                      denominator_root_cause_status=json.loads(root_cause.read_text(encoding='utf-8'))['status'])
    return result


def scene_summary(run, scenes):
    if not scenes or len(scenes) != run['scene_count']:
        raise ValueError('Scene inventory count differs from the run')
    timestamps = [scene['acquisition_utc'] for scene in scenes]
    if any(not run['dates'][0] <= date[:10] < run['dates'][1] for date in timestamps):
        raise ValueError('Actual scene date outside the fixed window')
    months = Counter(date[5:7] for date in timestamps)
    return dict(year=run['year'], variant=run['variant'], scene_count=len(scenes),
                first_acquisition_utc=min(timestamps), last_acquisition_utc=max(timestamps),
                january_scenes=months['01'], february_scenes=months['02'], march_scenes=months['03'],
                april_scenes=months['04'], missing_months=','.join(m for m in ('01', '02', '03', '04') if not months[m]),
                window_policy='January 1 inclusive to May 1 exclusive; not widened')


def link_evidence(evidence):
    """Enrich an already verified manifest offline, without recomputing raster exports."""
    path = ROOT / 'manifests' / f'dayal_{evidence.name}.csv'
    with path.open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        directory = evidence / row['variant'] / row['year']
        run = json.loads((directory / 'run.json').read_text(encoding='utf-8'))
        record = json.loads((directory / 'validation_real.json').read_text(encoding='utf-8'))
        if (row['asset_uri'] != run['asset_ids'][row['product']] or row['commit'] != run['producing_commit']
                or row['commit'] != record['producing_commit'] or row['sha256'] != record['tiffs'][row['product']]['sha256']):
            raise ValueError('Manifest differs from existing producer verification')
        references = manifest_evidence(run, record, evidence)
        for name, value in references.items():
            if name.endswith('_path') and not (ROOT / value).is_file():
                raise FileNotFoundError(value)
        row.update(references)
    table(path, rows)
    print('Linked scene, sensor-count and coverage evidence for', len(rows), 'manifest products')


def jobs(grid):
    return [(int(y), 'primary') for y in grid['source_contract']['sensor_by_year']] + [
        (2025, v) for v in grid['source_contract']['sensitivity_2025']]


def region(ee, grid):
    w, s, e, n = grid['bounds']
    return ee.Geometry.Rectangle([w + 1, s + 1, e - 1, n - 1], grid['crs'], False)


def asset_exists(ee, asset):
    try:
        ee.data.getAsset(asset)
        return True
    except ee.EEException as exc:
        if 'not found' in str(exc).lower() or 'does not exist' in str(exc).lower():
            return False
        raise


def folder(ee, asset):
    if not asset_exists(ee, asset):
        ee.data.createAsset({'type': 'FOLDER'}, asset)


def source_commit():
    # Evidence may be accumulating; producing source/config must already be committed.
    paths = ['config/grid.json', 'config/aoi.geojson', 'config/classes.csv', 'gee/prep']
    if subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', *paths], cwd=ROOT).returncode:
        raise RuntimeError('Commit source and contract changes before exporting')
    untracked = subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard', '--', *paths], cwd=ROOT)
    if untracked.strip():
        raise RuntimeError('Uncommitted source files must be committed before exporting')
    return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()


def submit(ee, grid, geometry, config, evidence, version):
    commit = source_commit()
    if (evidence / 'contract.json').exists():
        raise FileExistsError('Release already exists; monitor/verify or choose a new version')
    parent = f"{config['asset_root']}/final/{version}"
    if asset_exists(ee, parent):
        raise FileExistsError(f'Refusing to reuse existing release folder: {parent}')
    # listOperations already contains task metadata; avoid a fresh network call
    # for every historical task in the producer's account.
    tasks = ee.data.listOperations()
    if any(version in t.get('metadata', {}).get('description', '') for t in tasks):
        raise RuntimeError('Matching export tasks already exist')
    aoi = ee.Geometry(geometry, None, False)
    mask = contract.ee_eligible(ee, grid, geometry)
    eligible = contract.eligible_pixels(grid, geometry)
    observed = mask.reduceRegion(ee.Reducer.sum().unweighted(), region(ee, grid),
                                 crs=grid['crs'], crsTransform=grid['transform'], maxPixels=10_000_000).getInfo()['eligible']
    if observed != int(eligible.sum()):
        raise ValueError(f'EE/local pixel-centre mismatch: {observed} != {eligible.sum()}')
    prepared_jobs = []
    for year, variant in jobs(grid):
        window = contract.dates(year, grid)
        raw = {s: contract.collection(ee, s, aoi, window, grid) for s in contract.sensors(year, variant, grid)}
        source = contract.merge(list(raw.values()))
        count = source.size().getInfo()
        if count == 0 or count > 65535:
            raise ValueError(f'{year}/{variant}: empty collection or UInt16 count overflow; window unchanged')
        scenes = source.toList(count).map(lambda x: ee.Image(x).toDictionary(contract.SCENE_FIELDS)).getInfo()
        for scene in scenes:
            scene['acquisition_utc'] = datetime.fromtimestamp(scene['system:time_start'] / 1000, timezone.utc).isoformat()
            if not window[0] <= scene['acquisition_utc'][:10] < window[1] or scene['PROCESSING_LEVEL'] != 'L2SP':
                raise ValueError('Source provenance differs from the requested window/processing level')
        counts = dict(Counter(s['SPACECRAFT_ID'] for s in scenes))
        expected_sensors = {'LANDSAT_' + str(int(s[-2:])) for s in raw}
        if set(counts) != expected_sensors:
            raise ValueError(f'Missing required sensor in {year}/{variant}: {counts}')
        prepared = contract.merge([c.map(lambda image, sensor=s: contract.prepare(ee, image, sensor, grid)) for s, c in raw.items()])
        ids = {p: f'{parent}/{variant}/{p}_{year}' for p in PRODUCTS}
        run = dict(year=year, variant=variant, scope='final', version=version,
                   producing_commit=commit, contract_sha256=contract.sha256(ROOT / 'config/grid.json'),
                   aoi_sha256=contract.sha256(ROOT / 'config/aoi.geojson'),
                   classes_sha256=contract.sha256(ROOT / 'config/classes.csv'),
                   grid_id=grid['grid_id'], aoi_version=grid['aoi_version'], dates=window,
                   sensors=counts, scene_count=count, eligible_pixels=int(eligible.sum()),
                   project=config['project'], asset_ids=ids, tasks={},
                   independent_reference_validation='not_evaluated; source exports are not independent reference truth',
                   consumer_access='not_evaluated under teammate accounts')
        prepared_jobs.append((run, scenes, contract.composite(ee, prepared, mask)))
        print(year, variant, count, counts, flush=True)
    # Complete every read-only check before creating the new remote release.
    folder(ee, f"{config['asset_root']}/final")
    folder(ee, parent)
    for variant in dict.fromkeys(v for _, v in jobs(grid)):
        folder(ee, f'{parent}/{variant}')
    save(evidence / 'contract.json', grid, exclusive=True)
    save(evidence / 'aoi.json', geometry, exclusive=True)
    for run, scenes, images in prepared_jobs:
        directory = evidence / run['variant'] / str(run['year'])
        save(directory / 'run.json', run, exclusive=True)
        save(directory / 'scenes.json', scenes, exclusive=True)
        for product, image in images.items():
            names, units, _, _ = PRODUCTS[product]
            properties = {k: run[k] for k in ('year', 'variant', 'scope', 'version', 'producing_commit',
                                              'contract_sha256', 'aoi_sha256', 'grid_id', 'aoi_version', 'scene_count')}
            properties.update(start_inclusive=run['dates'][0], end_exclusive=run['dates'][1],
                              band_order_json=json.dumps(names), band_units_json=json.dumps(units),
                              sensor_counts_json=json.dumps(run['sensors'], sort_keys=True))
            task = ee.batch.Export.image.toAsset(
                image=image.set(properties), description=f"dayal_{version}_{run['variant']}_{product}_{run['year']}",
                assetId=run['asset_ids'][product], region=region(ee, grid), crs=grid['crs'],
                crsTransform=grid['transform'], pyramidingPolicy={'.default': 'sample'}, maxPixels=10_000_000)
            task.start()
            run['tasks'][product] = task.id
            save(directory / 'run.json', run)
            print('submitted', run['year'], run['variant'], product, task.id, flush=True)


def status(ee, evidence):
    grid = json.loads((evidence / 'contract.json').read_text(encoding='utf-8'))
    expected = {evidence / variant / str(year) / 'run.json' for year, variant in jobs(grid)}
    actual = set(evidence.glob('*/*/run.json'))
    if actual != expected:
        raise RuntimeError('Incomplete release run inventory; inspect before taking further action')
    records = []
    for path in sorted(actual):
        run = json.loads(path.read_text(encoding='utf-8'))
        tasks = ee.data.getTaskStatus(list(run['tasks'].values()))
        save(path.parent / 'tasks.json', tasks)
        records.extend(dict(year=run['year'], variant=run['variant'], **t) for t in tasks)
        print(run['year'], run['variant'], [t['state'] for t in tasks], flush=True)
        if set(run['tasks']) != set(PRODUCTS):
            raise RuntimeError(f'Partial submission at {path}; inspect before taking further action')
    if not records:
        raise RuntimeError('No release runs found')
    if any(t['state'] in ('FAILED', 'CANCELLED') for t in records):
        raise RuntimeError('An export failed; inspect saved task records')
    return all(t['state'] == 'COMPLETED' for t in records)


def download(ee, image, grid, product):
    names, _, _, _ = PRODUCTS[product]
    image = image.float().unmask(-9999, False) if product == 'stack' else image.int32().unmask(-1, False)
    arrays = []
    for row in range(0, grid['height'], 200):
        affine = list(grid['transform'])
        affine[5] += row * affine[4]
        url = image.getDownloadURL(dict(crs=grid['crs'], crs_transform=affine,
                                       dimensions=[grid['width'], min(200, grid['height'] - row)], format='NPY'))
        with urllib.request.urlopen(url, timeout=120) as response:
            data = np.load(io.BytesIO(response.read()), allow_pickle=False)
        if list(data.dtype.names or []) != names:
            raise ValueError('Downloaded band order differs')
        arrays.append(np.stack([data[name] for name in names]))
    return np.concatenate(arrays, axis=1)


def write_tiff(path, data, product, grid):
    """Portable GeoTIFF, explicit QA eligibility band, GDAL units and nodata metadata."""
    if path.exists():
        raise FileExistsError(path)
    names, units, dtype, nodata = PRODUCTS[product]
    xml = ET.Element('GDALMetadata')
    for i, (name, unit) in enumerate(zip(names, units)):
        ET.SubElement(xml, 'Item', name='DESCRIPTION', sample=str(i), role='description').text = name
        ET.SubElement(xml, 'Item', name='UNITTYPE', sample=str(i), role='unittype').text = unit
    tags = [(33550, 'd', 3, (30., 30., 0.), False),
            (33922, 'd', 6, (0., 0., 0., grid['transform'][2], grid['transform'][5], 0.), False),
            (34735, 'H', 20, (1, 1, 0, 4, 1024, 0, 1, 1, 1025, 0, 1, 1,
                              3072, 0, 1, 32643, 3076, 0, 1, 9001), False),
            (42112, 's', 0, ET.tostring(xml, encoding='unicode'), False)]
    if nodata is not None:
        tags.append((42113, 's', 0, str(nodata), False))
    path.parent.mkdir(parents=True, exist_ok=True)
    tifffile.imwrite(path, data.astype(dtype), photometric='minisblack', planarconfig='separate',
                     compression='deflate', metadata=None, extratags=tags)


def reopen_tiff(path, data, product, grid):
    names, units, dtype, nodata = PRODUCTS[product]
    with tifffile.TiffFile(path) as tif:
        geo, page = tif.geotiff_metadata, tif.pages[0]
        if (geo['ProjectedCSTypeGeoKey'] != 32643 or geo['ModelPixelScale'] != [30., 30., 0.]
                or geo['ModelTiepoint'] != [0., 0., 0., grid['transform'][2], grid['transform'][5], 0.]):
            raise ValueError('Reopened GeoTIFF grid mismatch')
        values = tif.asarray()
        if values.shape != (len(names), grid['height'], grid['width']) or str(values.dtype) != dtype:
            raise ValueError('GeoTIFF dimensions or dtype mismatch')
        if not np.array_equal(values, data):
            raise ValueError('GeoTIFF pixels differ from reopened EE asset')
        tag = page.tags.get('GDAL_NODATA')
        if (None if tag is None else float(tag.value)) != nodata:
            raise ValueError('GeoTIFF nodata differs')
        xml = ET.fromstring(page.tags['GDAL_METADATA'].value)
        for i, (name, unit) in enumerate(zip(names, units)):
            if xml.find(f"Item[@sample='{i}'][@name='DESCRIPTION']").text != name or xml.find(
                    f"Item[@sample='{i}'][@name='UNITTYPE']").text != unit:
                raise ValueError('GeoTIFF band name/unit mismatch')
    return dict(path=str(path.resolve()), sha256=contract.sha256(path),
                shape=list(values.shape), dtype=str(values.dtype), nodata=nodata)


def validate_arrays(stack, qa, eligible, count):
    if stack.shape != (7, *eligible.shape) or qa.shape != (3, *eligible.shape):
        raise ValueError('Downloaded shape mismatch')
    if not np.all(qa[:, ~eligible] == -1) or not np.all(qa[2, eligible] == 1):
        raise ValueError('EE/local binary AOI masks differ')
    if np.any(qa[:2, eligible] < 0) or np.any(qa[:2, eligible] > count):
        raise ValueError('Observation count outside scene count bounds')
    valid = stack != -9999
    expected = (qa[[0] * 6 + [1]] > 0) & eligible
    if not np.array_equal(valid, expected) or not np.isfinite(stack[valid]).all():
        raise ValueError('Stack/QA validity differs or nonfinite observations')
    return valid


def verify(ee, evidence, data_dir):
    grid = json.loads((evidence / 'contract.json').read_text(encoding='utf-8'))
    geometry = json.loads((evidence / 'aoi.json').read_text(encoding='utf-8'))
    eligible = contract.eligible_pixels(grid, geometry)
    cells = contract.cell_counts(eligible)
    table(evidence / 'cell_eligibility.csv', [dict(cell_id=f'r{r:03d}_c{c:03d}',
          eligible_pixel_count=int(cells[r, c])) for r, c in zip(*np.where(cells > 0))])
    manifests, coverage_rows, scene_rows, arrays, cell_rows, summaries = [], [], [], {}, [], []
    for path in sorted(evidence.glob('*/*/run.json')):
        run = json.loads(path.read_text(encoding='utf-8'))
        if run['contract_sha256'] != contract.sha256(evidence / 'contract.json'):
            raise ValueError('Run contract differs from the frozen release contract')
        downloaded, metadata = {}, {}
        validation_path = path.parent / 'validation_real.json'
        for product, (names, units, dtype, nodata) in PRODUCTS.items():
            image = ee.Image(run['asset_ids'][product])
            info = image.getInfo()
            for name in ('contract_sha256', 'producing_commit', 'variant', 'version'):
                if info['properties'].get(name) != run[name]:
                    raise ValueError(f'Asset provenance mismatch: {name}')
            if (info['properties'].get('start_inclusive') != run['dates'][0]
                    or info['properties'].get('end_exclusive') != run['dates'][1]
                    or info['properties'].get('scene_count') != run['scene_count']
                    or info['properties'].get('band_units_json') != json.dumps(units)):
                raise ValueError('Asset season/count/units differ from the release record')
            if [b['id'] for b in info['bands']] != names:
                raise ValueError('Asset band order mismatch')
            for band in info['bands']:
                if band['crs'] != grid['crs'] or band['crs_transform'] != grid['transform'] or band['dimensions'] != [grid['width'], grid['height']]:
                    raise ValueError('Reopened asset grid mismatch')
                actual_type = band['data_type']
                if (dtype == 'float32' and actual_type['precision'] != 'float') or (
                        dtype == 'uint16' and (actual_type['precision'], actual_type['min'], actual_type['max']) != ('int', 0, 65535)):
                    raise ValueError('Reopened asset dtype mismatch')
            downloaded[product] = download(ee, image, grid, product)
            metadata[product] = info
        stack, qa = downloaded['stack'], downloaded['qa']
        valid = validate_arrays(stack, qa, eligible, run['scene_count'])
        qa[:, ~eligible] = 0
        masks = {'optical': valid[:6].all(axis=0), 'thermal': valid[6], 'optical_thermal_joint': valid.all(axis=0)}
        rows = [dict(year=run['year'], variant=run['variant'], domain=name,
                     eligible_pixels=int(eligible.sum()), valid_pixels=int(mask.sum()),
                     valid_fraction=float(mask.sum() / eligible.sum()), evidence='real_reopened_ee_asset_and_geotiff')
                for name, mask in masks.items()]
        record = dict(year=run['year'], variant=run['variant'], evidence='real_reopened_ee_asset_and_geotiff',
                      validated_utc=datetime.now(timezone.utc).isoformat(),
                      coverage=rows, assets=metadata, tiffs={}, producing_commit=run['producing_commit'],
                      optical_without_thermal=int((masks['optical'] & ~masks['thermal']).sum()),
                      thermal_without_optical=int((masks['thermal'] & ~masks['optical']).sum()),
                      class_validity='not_evaluated; Dayal source exports contain no classes',
                      independent_reference_validation='not_evaluated',
                      distributions={name: dict(min=float(v[m].min()), max=float(v[m].max()),
                                               median=float(np.median(v[m]))) if m.any() else None
                                     for name, v, m in zip(contract.BANDS, stack, valid)})
        for product, (_, _, dtype, _) in PRODUCTS.items():
            local = data_dir / 'final' / run['version'] / run['variant'] / f"{product}_{run['year']}.tif"
            data = downloaded[product].astype(dtype)
            if not local.exists():
                write_tiff(local, data, product, grid)
            record['tiffs'][product] = reopen_tiff(local, data, product, grid)
            manifests.append(dict(product=product, year=run['year'], scope='final', variant=run['variant'],
                                  version=run['version'], grid_id=run['grid_id'], crs=grid['crs'],
                                  band_order=','.join(PRODUCTS[product][0]), units=','.join(PRODUCTS[product][1]),
                                  nodata='-9999 per band' if product == 'stack' else 'none; use eligible band',
                                  asset_uri=run['asset_ids'][product],
                                  relative_path=str(local.relative_to(data_dir)),
                                  sha256=record['tiffs'][product]['sha256'], commit=run['producing_commit'],
                                  contract_sha256=run['contract_sha256'], scene_count=run['scene_count'],
                                  start_inclusive=run['dates'][0], end_exclusive=run['dates'][1], status='producer_verified',
                                  consumer_access='not_evaluated', **manifest_evidence(run, record, evidence)))
        save(validation_path, record)
        coverage_rows.extend(rows)
        by_domain = {name: contract.cell_counts(mask) for name, mask in masks.items()}
        cell_rows.extend(dict(year=run['year'], variant=run['variant'], cell_id=f'r{r:03d}_c{col:03d}',
                              eligible_pixel_count=int(cells[r, col]),
                              **{f'{name}_valid_pixels': int(counts[r, col]) for name, counts in by_domain.items()})
                         for r, col in zip(*np.where(cells > 0)))
        scenes = json.loads((path.parent / 'scenes.json').read_text(encoding='utf-8'))
        summaries.append(scene_summary(run, scenes))
        scene_rows.extend(dict(year=run['year'], variant=run['variant'], **scene) for scene in scenes)
        arrays[(run['year'], run['variant'])] = (stack, masks)
        print('verified', run['year'], run['variant'], [(r['domain'], round(r['valid_fraction'], 6)) for r in rows], flush=True)
    # Sensor comparison uses identical valid support, never unmatched raw means.
    reference, ref_masks = arrays[(2025, 'primary')]
    sensitivity = []
    for variant in ('l8_only', 'l9_only'):
        other, other_masks = arrays[(2025, variant)]
        for i, band in enumerate(contract.BANDS):
            domain = 'optical' if i < 6 else 'thermal'
            support = ref_masks[domain] & other_masks[domain]
            delta = other[i, support].astype('float64') - reference[i, support]
            sensitivity.append(dict(variant=variant, band=band, common_valid_pixels=int(support.sum()),
                                    mean_difference=float(delta.mean()) if delta.size else None,
                                    median_difference=float(np.median(delta)) if delta.size else None,
                                    rmse=float(np.sqrt(np.mean(delta ** 2))) if delta.size else None,
                                    evidence='real_reopened_assets; sensitivity minus combined primary'))
    table(evidence / 'coverage.csv', coverage_rows)
    table(evidence / 'scenes.csv', scene_rows)
    table(evidence / 'scene_summary.csv', summaries)
    table(evidence / 'sensitivity_2025.csv', sensitivity)
    table(evidence / 'annual_source_cell_coverage.csv', cell_rows)
    years = sorted(year for year, variant in arrays if variant == 'primary')
    periods = list(zip(years, years[1:])) + [(years[0], years[-1])]
    period_rows = []
    for start, end in periods:
        for threshold in (.5, .8, .9):
            for domain in ('optical', 'thermal', 'optical_thermal_joint'):
                result = contract.coverage(eligible, arrays[(start, 'primary')][1][domain],
                                           arrays[(end, 'primary')][1][domain], threshold=threshold)
                period_rows.append(dict(start_year=start, end_year=end, domain=domain,
                    minimum_joint_coverage=threshold, included_cells=int(result['included'].sum()),
                    excluded_cells=int(((cells > 0) & ~result['included']).sum()),
                    common_valid_pixels=int(result['common_valid'].sum()),
                    class_dependent_analysis='not_evaluated; requires compatible v2 class-valid masks'))
    table(evidence / 'period_source_coverage.csv', period_rows)
    table(ROOT / 'manifests' / f'dayal_{evidence.name}.csv', manifests)
    save(evidence / 'completion.json', dict(status='producer_verified', products=len(manifests),
          validated_utc=datetime.now(timezone.utc).isoformat(),
          grid_id=grid['grid_id'], eligible_pixels=int(eligible.sum()), cells=int((cells > 0).sum()),
          partial_cells=int(((cells > 0) & (cells < 100)).sum()),
          navya_denominator_cause_status='unresolved', navya_denominator_requirement_complete=False,
          navya_denominator_reconciliation_path='reconciliation_v1/navya_denominator_reconciliation.json',
          downstream_reanalysis='required on updated source release by respective owners',
          consumer_access='not_evaluated under teammate accounts', independent_reference_validation='not_evaluated'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['submit', 'status', 'verify', 'link-evidence'])
    parser.add_argument('--version', default='shared_contract_v2')
    parser.add_argument('--data-dir', type=Path, default=Path(os.environ.get('GIS_DATA_DIR', ROOT / 'GIS_DATA_DIR')))
    args = parser.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]+', args.version):
        parser.error('Version must be a single safe path component')
    evidence = ROOT / 'results/prep' / args.version
    if args.action == 'link-evidence':
        link_evidence(evidence)
        return
    import ee
    config = json.loads((ROOT / 'config/earthengine.json').read_text(encoding='utf-8'))
    ee.Initialize(project=config['project'])
    if args.action == 'submit':
        submit(ee, *contract.load(), config, evidence, args.version)
    elif args.action == 'status':
        print('all_completed:', status(ee, evidence))
    else:
        if not status(ee, evidence):
            raise RuntimeError('Wait for completed exports before verifying')
        verify(ee, evidence, args.data_dir.resolve())


if __name__ == '__main__':
    main()
