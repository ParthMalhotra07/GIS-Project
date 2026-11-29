"""Dayal's current source contract. No rasterio, authentication, or I/O on import."""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[2]
OPTICAL = ['blue', 'green', 'red', 'nir', 'swir1', 'swir2']
BANDS = OPTICAL + ['lst_k']
QA_BANDS = ['n_opt', 'n_temp', 'eligible']
SCENE_FIELDS = ['system:index', 'system:time_start', 'LANDSAT_PRODUCT_ID',
                'SPACECRAFT_ID', 'WRS_PATH', 'WRS_ROW', 'CLOUD_COVER', 'PROCESSING_LEVEL']


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(root=ROOT):
    root = Path(root)
    grid = json.loads((root / 'config/grid.json').read_text(encoding='utf-8'))
    aoi = json.loads((root / grid['aoi_path']).read_text(encoding='utf-8'))
    if (grid['crs'], grid['width'], grid['height'], grid['transform']) != (
            'EPSG:32643', 1100, 1120, [30, 0, 776640, 0, -30, 1433340]):
        raise ValueError('Fixed project grid changed')
    if any(grid[k] != grid['full_grid'][k] for k in ('width', 'height', 'transform', 'bounds')):
        raise ValueError('Full-grid contract mismatch')
    if grid['season']['end_exclusive'][5:] != '05-01' or grid['season']['start_inclusive'][5:] != '01-01':
        raise ValueError('Primary window must be January 1 inclusive to May 1 exclusive')
    if aoi['features'][0]['properties']['aoi_version'] != grid['aoi_version']:
        raise ValueError('AOI version mismatch')
    with (root / 'config/classes.csv').open(encoding='utf-8', newline='') as f:
        classes = {int(r['class_id']): r['class_name'] for r in csv.DictReader(f)}
    if classes != {1: 'built-up', 2: 'vegetation', 3: 'agriculture/barren', 4: 'water'}:
        raise ValueError('Fixed class codes changed')
    return grid, aoi['features'][0]['geometry']


def dates(year, grid):
    if str(year) not in grid['source_contract']['sensor_by_year']:
        raise ValueError(f'Unsupported year: {year}')
    return [f'{year}-01-01', f'{year}-05-01']


def sensors(year, variant, grid):
    dates(year, grid)
    if variant == 'primary':
        return grid['source_contract']['sensor_by_year'][str(year)]
    if year == 2025 and variant in grid['source_contract']['sensitivity_2025']:
        return grid['source_contract']['sensitivity_2025'][variant]
    raise ValueError('Sensor sensitivities are defined only for 2025')


def bounds(geometry):
    """Fail closed if the accepted rectangle ever changes shape."""
    ring, = geometry['coordinates']
    x, y = zip(*ring)
    west, south, east, north = min(x), min(y), max(x), max(y)
    if (geometry['type'] != 'Polygon' or len(ring) != 5 or ring[0] != ring[-1]
            or set(map(tuple, ring)) != {(west, south), (west, north), (east, south), (east, north)}):
        raise ValueError('Expected the unchanged accepted rectangular AOI')
    return west, south, east, north


def eligible_pixels(grid, geometry):
    west, south, east, north = bounds(geometry)
    a, b, c, d, e, f = grid['transform']
    cols, rows = np.meshgrid(np.arange(grid['width']) + .5, np.arange(grid['height']) + .5)
    lon, lat = Transformer.from_crs(grid['crs'], 4326, always_xy=True).transform(
        a * cols + b * rows + c, d * cols + e * rows + f)
    return (lon >= west) & (lon <= east) & (lat >= south) & (lat <= north)


def ee_eligible(ee, grid, geometry):
    west, south, east, north = bounds(geometry)
    centres = ee.Image.pixelLonLat().reproject(grid['crs'], grid['transform'])
    lon, lat = centres.select('longitude'), centres.select('latitude')
    return lon.gte(west).And(lon.lte(east)).And(lat.gte(south)).And(lat.lte(north)).rename('eligible')


def bitmask(bits):
    return sum(1 << bit for bit in bits)


def prepare(ee, image, sensor, grid):
    source = grid['source_contract']
    adapter = source['sensors'][sensor]
    qa, sat = image.select('QA_PIXEL'), image.select('QA_RADSAT')
    clear = qa.bitwiseAnd(bitmask(adapter['qa_pixel_excluded_bits'])).eq(0).And(
        sat.bitwiseAnd(bitmask(adapter['shared_radsat_excluded_bits'])).eq(0))
    sr, st = image.select(adapter['optical_bands']), image.select(adapter['thermal_band'])
    optical_valid = clear.And(sat.bitwiseAnd(bitmask(adapter['optical_saturation_bits'])).eq(0)).And(
        sr.mask().reduce(ee.Reducer.min())).And(sr.gt(0).reduce(ee.Reducer.min()))
    thermal_valid = clear.And(sat.bitwiseAnd(bitmask(adapter['thermal_saturation_bits'])).eq(0)).And(
        st.mask()).And(st.gt(0))
    # Preserve negative reflectance and independent ASTER/ST gaps. Never clip values.
    return ee.Image(sr.updateMask(optical_valid).multiply(source['optical_scale']).add(
        source['optical_offset']).rename(OPTICAL).addBands(st.updateMask(thermal_valid).multiply(
            source['thermal_scale']).add(source['thermal_offset']).rename('lst_k'))
        .copyProperties(image, SCENE_FIELDS))


def collection(ee, sensor, geometry, window, grid):
    return (ee.ImageCollection(f'LANDSAT/{sensor}/C02/T1_L2').filterBounds(geometry)
            .filterDate(*window).filter(ee.Filter.eq('PROCESSING_LEVEL', grid['source_contract']['processing_level']))
            .sort('system:time_start'))


def merge(collections):
    first, *rest = collections
    for other in rest:
        first = first.merge(other)
    return first.sort('system:time_start')


def composite(ee, prepared, mask):
    return {
        'stack': prepared.median().select(BANDS).float().updateMask(mask),
        'qa': prepared.select(['blue', 'lst_k']).count().rename(QA_BANDS[:2])
            .unmask(0, False).addBands(mask).uint16().updateMask(mask),
    }


def cell_counts(mask, block=10):
    mask = np.asarray(mask)
    if mask.ndim != 2 or mask.dtype != bool or block <= 0:
        raise ValueError('A two-dimensional Boolean mask and positive block size are required')
    h, w = mask.shape
    padded = np.pad(mask, ((0, (-h) % block), (0, (-w) % block)))
    return padded.reshape(padded.shape[0] // block, block, padded.shape[1] // block, block).sum(axis=(1, 3))


def coverage(eligible, *valid_masks, threshold=.8):
    """Common support of every supplied endpoint AND required validity domain."""
    if not valid_masks or not 0 <= threshold <= 1:
        raise ValueError('Provide at least one explicit validity mask and a threshold in [0,1]')
    eligible = np.asarray(eligible)
    if eligible.dtype != bool:
        raise ValueError('Boolean eligibility required')
    joint = eligible.copy()
    for mask in valid_masks:
        mask = np.asarray(mask)
        if mask.dtype != bool or mask.shape != eligible.shape:
            raise ValueError('Aligned Boolean validity masks required')
        joint &= mask
    denominator, valid = cell_counts(eligible), cell_counts(joint)
    fraction = np.divide(valid, denominator, out=np.full(denominator.shape, np.nan), where=denominator > 0)
    return dict(eligible=denominator, valid=valid, fraction=fraction,
                included=(denominator > 0) & (fraction >= threshold), common_valid=joint)


def class_fractions(classes, class_valid, eligible, common_valid=None):
    """Annual denominator is valid classes; matched endpoints use explicit common support."""
    classes, class_valid, eligible = map(np.asarray, (classes, class_valid, eligible))
    if classes.shape != eligible.shape or class_valid.shape != eligible.shape or class_valid.dtype != bool:
        raise ValueError('Aligned classes and explicit Boolean class validity required')
    if np.any(class_valid & ~np.isin(classes, [1, 2, 3, 4])):
        raise ValueError('Valid class pixels must use class codes 1..4')
    valid = class_valid & eligible
    if common_valid is not None:
        common_valid = np.asarray(common_valid)
        if common_valid.shape != eligible.shape or common_valid.dtype != bool or np.any(common_valid & ~valid):
            raise ValueError('Common support must be a Boolean subset of this endpoint validity')
        valid = common_valid
    denominator = cell_counts(valid)
    return {code: np.divide(cell_counts(valid & (classes == code)), denominator,
                           out=np.full(denominator.shape, np.nan), where=denominator > 0)
            for code in range(1, 5)}
