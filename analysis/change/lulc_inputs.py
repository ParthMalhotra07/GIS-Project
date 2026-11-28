"""Manifest-selected LULC verification and exact-grid, read-only EE download.

Dayal Gupta implementing Pulkit Pandey's Phase 2 assignment. Consumer copies
are separate from producer products; no producer manifest is rewritten.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from affine import Affine
import numpy as np
import rasterio
from rasterio.windows import Window

from .audit import check_claims, local_candidates, records
from .grid import check_alignment, fingerprint
from gee.prep.final import download_tile

YEARS = (2005, 2010, 2015, 2020, 2025)


def class_validity(values, masks=None, nodata=0):
    """Reject unknown UNMASKED values; 0, explicit nodata and masks are missing.

    Non-integer values must never be truncated into legitimate class codes.
    Masked invalid-looking values are not observations and are ignored.
    """
    array = np.ma.asarray(values)
    data = np.ma.getdata(array)
    exposed = ~np.ma.getmaskarray(array)
    if masks is not None:
        if np.shape(masks) != data.shape:
            raise ValueError('Class raster mask shape differs from values')
        exposed &= np.asarray(masks) != 0
    missing = data == 0
    if nodata is not None:
        missing |= data == nodata
    codes = np.isin(data, [1, 2, 3, 4])
    bad = exposed & ~missing & ~codes
    if np.any(bad):
        raise ValueError(f'Unexpected unmasked class values: {np.unique(data[bad])[:12].tolist()}')
    return exposed & ~missing & codes


def select_release(manifest, version, grid, config):
    """An explicit version is mandatory; do not infer a preferred ready row."""
    rows = [r for r in records(manifest) if (r['product'], r['scope'], r['version'])
            == ('lulc', 'final', version)]
    if len(rows) != len(YEARS) or {int(r['year']) for r in rows} != set(YEARS):
        raise ValueError(f'Expected exactly five final LULC rows for explicit version {version}')
    for row in rows:
        if 'failed' in row['status'].lower() or row['status'] in ('pending', 'PENDING', ''):
            raise ValueError(f"Rejected/pending release {row['year']}: {row['status']}")
        errors = check_claims(row, grid, config)
        if errors:
            raise ValueError('; '.join(errors))
    return {int(r['year']): r for r in rows}


def windows(height, width, block_size=256, *, row=0, col=0):
    if not isinstance(block_size, int) or isinstance(block_size, bool) or block_size <= 0:
        raise ValueError('Positive integer processing block size required')
    for r in range(row, row + height, block_size):
        for c in range(col, col + width, block_size):
            yield Window(c, r, min(block_size, col+width-c), min(block_size, row+height-r))


def inspect_lulc(path, grid):
    with rasterio.open(path) as source:
        check_alignment(source, grid)
        if source.count != 1 or source.descriptions != ('class_id',):
            raise ValueError('Expected single band with description class_id')
        if source.dtypes != ('uint8',) or source.nodata != 0:
            raise ValueError(f'Expected Byte LULC with nodata=0, got {source.dtypes}, {source.nodata}')
        observed = set()
        valid = 0
        masks_count = 0
        for window in windows(source.height, source.width):
            data = source.read(1, window=window)
            mask = source.read_masks(1, window=window) != 0
            validity = class_validity(data, mask, source.nodata)
            valid += int(validity.sum())
            masks_count += int(mask.sum())
            observed.update(int(x) for x in np.unique(data[mask]))
        return dict(path=str(Path(path).resolve()), sha256=fingerprint(path),
                    crs=str(source.crs), ee_affine=list(source.transform)[:6],
                    gdal_geotransform=list(source.transform.to_gdal()), bounds=list(source.bounds),
                    width=source.width, height=source.height, band_count=source.count,
                    descriptions=list(source.descriptions), dtypes=list(source.dtypes), nodata=source.nodata,
                    mask_flags=[[v.name for v in f] for f in source.mask_flag_enums],
                    unmasked_class_codes=sorted(observed), source_mask_nonzero_pixels=masks_count,
                    valid_class_pixels_full_domain=valid)


def fetch_ee(row, path, grid, config, manifest_sha):
    """Download original class values plus independent mask; never classify/resample.

    The EE band is checked as Byte on the native exact grid before safe uint16
    transport. The producer's >0 mask is transferred independently, so valid-
    looking masked values cannot become valid merely through unmask(0).
    """
    import ee
    import certifi
    # macOS framework Python may not have a system CA bundle configured for
    # urllib (the existing downloader). Keep TLS verification enabled.
    os.environ.setdefault('SSL_CERT_FILE', certifi.where())
    ee.Initialize(project=config['project'])
    image = ee.Image(row['asset_uri'])
    info = image.getInfo()
    bands = info['bands']
    if len(bands) != 1 or bands[0]['id'] != 'class_id':
        raise ValueError('EE source is not a single class_id band')
    band = bands[0]
    dtype = band['data_type']
    if (band['crs'] != grid.crs or band['crs_transform'] != list(grid.affine)[:6]
            or band['dimensions'] != [grid.width, grid.height]):
        raise ValueError(f"EE source grid mismatch: {band}")
    if (dtype['precision'], dtype.get('min'), dtype.get('max')) != ('int', 0, 255):
        raise ValueError(f'EE class band must be Byte before transport, got {dtype}')
    packed = image.unmask(0, False).addBands(
        image.mask().gt(0).unmask(0, False).rename('source_mask'))
    transport_grid = dict(crs=grid.crs, transform=list(grid.affine)[:6], width=grid.width)
    path = Path(path)
    sidecar = path.with_suffix('.source.json')
    if path.exists() or sidecar.exists():
        raise FileExistsError(f'Refusing to overwrite consumer copy: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.lulc-download-', dir=path.parent) as temporary:
        candidate = Path(temporary)/path.name
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
            with rasterio.open(candidate, 'w', driver='GTiff', width=grid.width, height=grid.height,
                               count=1, crs=grid.crs, transform=grid.affine, dtype='uint8', nodata=0,
                               compress='deflate', tiled=True) as output:
                for r in range(0, grid.height, 250):
                    height = min(250, grid.height-r)
                    values = download_tile(packed, transport_grid, r, height, 0, 'uint16',
                                           ['class_id', 'source_mask'])
                    if not np.isin(values[1], [0,1]).all() or values[0].max() > 255:
                        raise ValueError('Transport changed source-mask or Byte class domain')
                    class_validity(values[0], values[1], 0)
                    window = Window(0,r,grid.width,height)
                    output.write(values[0].astype('uint8'), 1, window=window)
                    output.write_mask((values[1]*255).astype('uint8'), window=window)
                output.set_band_description(1, 'class_id')
                output.update_tags(consumer='Dayal Gupta / Pulkit Phase 2', source_asset=row['asset_uri'],
                                   source_version=row['version'], source_year=row['year'])
        local = inspect_lulc(candidate, grid)
        source = dict(downloaded_at_utc=datetime.now(timezone.utc).isoformat(),
                      manifest_sha256=manifest_sha, manifest_row=row, ee_info=info,
                      sha256=local['sha256'], transport='native affine/dimensions; original Byte values + separate EE mask>0',
                      nodata='0 excluded in addition to source mask; consumer GeoTIFF nodata tag=0',
                      producing_commit=row['commit'], producing_commit_status='manifest declaration; exact producer execution not independently established',
                      source_identity='authenticated EE asset selected by manifest; not the unreopened Drive TIFF',
                      source_scope='final')
        candidate.replace(path)
        sidecar.write_text(json.dumps(source, indent=2)+'\n')


def resolve_inputs(root, data_dir, grid, config, version, download=False):
    manifest = Path(root)/'manifests/parth.csv'
    manifest_sha = fingerprint(manifest)
    selected = select_release(manifest, version, grid, config)
    sources, audit = {}, []
    for year, row in sorted(selected.items()):
        candidates = local_candidates(row, data_dir)
        path = next((p for p in candidates if p.is_file()), None)
        origin = 'manifest-resolved local producer file'
        provenance = None
        if path is None:
            path = Path(data_dir)/'consumers/pulkit/lulc'/version/f'lulc_{year}.tif'
            sidecar = path.with_suffix('.source.json')
            if not path.exists():
                if not download:
                    raise FileNotFoundError(f'{year}: no manifest TIFF or verified consumer copy. Use --download-ee or obtain {row["file_uri"]}')
                ee_config = json.loads((Path(root)/'config/earthengine.json').read_text())
                fetch_ee(row, path, grid, ee_config, manifest_sha)
            if not sidecar.is_file():
                raise ValueError(f'Missing consumer provenance: {sidecar}')
            provenance = json.loads(sidecar.read_text())
            if (provenance['manifest_row'] != row or provenance['manifest_sha256'] != manifest_sha
                    or provenance['sha256'] != fingerprint(path)):
                raise ValueError(f'Stale/tampered consumer copy: {path}')
            origin = 'exact-grid consumer download of manifest EE asset'
        metadata = inspect_lulc(path, grid)
        entry = dict(year=year, manifest_row=row, manifest_sha256=manifest_sha,
                     origin=origin, local=metadata, source_provenance=provenance,
                     status='verified', limitations=[
                         'Exact map-source season and execution provenance require Parth confirmation',
                         'Classification accuracy is not independently established by spectral labels'])
        sources[year] = path
        audit.append(entry)
    return sources, audit
