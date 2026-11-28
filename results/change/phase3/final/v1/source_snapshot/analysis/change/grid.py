"""Fixed 300 m cells derived only from integer full-study pixel offsets."""
from dataclasses import dataclass
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from affine import Affine
import fiona
import numpy as np
from pyproj import Transformer
from rasterio.crs import CRS
from rasterio.transform import array_bounds
import shapely
from shapely.geometry import box, mapping, shape
from shapely.ops import transform

from gee.prep import final

ROOT = Path(__file__).resolve().parents[2]
BLOCK = 10


@dataclass(frozen=True)
class Grid:
    source_grid_id: str
    aoi_version: str
    crs: str
    affine: Affine
    width: int
    height: int

    def __post_init__(self):
        if CRS.from_user_input(self.crs) != CRS.from_epsg(32643):
            raise ValueError('Expected EPSG:32643')
        a, b, _, d, e, _ = self.affine[:6]
        if (a, b, d, e) != (30, 0, 0, -30):
            raise ValueError('Expected north-up 30 m source pixels')
        if any(not isinstance(n, int) or isinstance(n, bool) or n <= 0
               for n in (self.width, self.height)):
            raise ValueError('Positive integer raster dimensions required')

    @property
    def grid_id(self):
        return self.source_grid_id + '_300M_V1'

    @property
    def shape(self):
        return self.height, self.width

    def window(self, row=0, col=0, height=None, width=None):
        height = self.height if height is None else height
        width = self.width if width is None else width
        if any(not isinstance(n, int) or isinstance(n, bool) for n in (row, col, height, width)):
            raise ValueError('Window offsets and dimensions must be integers')
        if min(row, col) < 0 or min(height, width) <= 0 or row+height > self.height or col+width > self.width:
            raise ValueError('Window outside full source domain')
        return Affine(self.affine.a,0,self.affine.c+30*col,
                      0,self.affine.e,self.affine.f-30*row), height, width


def load_contract(root=ROOT):
    root = Path(root)
    config = json.loads((root / 'config/grid.json').read_text())
    aoi = json.loads((root / config['aoi_path']).read_text())
    if config['transform_order'] != ['xScale', 'xShear', 'xOrigin', 'yShear', 'yScale', 'yOrigin']:
        raise ValueError('Unrecognized affine order; GDAL order must not be used as EE order')
    for key in ('transform', 'width', 'height', 'bounds'):
        if config[key] != config['full_grid'][key]:
            raise ValueError(f'Full-study contract disagrees with top-level {key}')
    grid = Grid(config['grid_id'], config['aoi_version'], config['crs'],
                Affine(*config['full_grid']['transform']), config['width'], config['height'])
    if not np.allclose(array_bounds(*grid.shape, grid.affine), config['bounds'], rtol=0, atol=1e-7):
        raise ValueError('Bounds disagree with affine and dimensions')
    features = aoi['features']
    if not features or any(f['properties']['aoi_version'] != grid.aoi_version for f in features):
        raise ValueError('AOI version mismatch')
    geometry = shapely.union_all([shape(f['geometry']) for f in features])
    if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in ('Polygon', 'MultiPolygon'):
        raise ValueError('Valid nonempty polygon AOI required')
    with (root/'config/classes.csv').open(newline='') as source:
        classes = list(csv.DictReader(source))
    expected = {1:'built-up',2:'vegetation',3:'agriculture/barren',4:'water'}
    if len(classes) != 4 or {int(r['class_id']):r['class_name'] for r in classes} != expected:
        raise ValueError('Class configuration differs from the shared 1..4 code contract (0=nodata)')
    return grid, geometry, config


def eligible_pixels(grid, wgs84_aoi):
    """Centre inclusion, including points on AOI boundary; never pad pixels.

    Reuse Dayal's accepted full-study rectangle implementation. For polygonal
    AOIs use the same inverse-projected centres, with covers/intersects semantics.
    Straight projected edges are deliberately not used as an AOI approximation.
    """
    geometry = mapping(wgs84_aoi)
    try:
        final.bbox(geometry)
    except (AssertionError, ValueError, KeyError):
        cols, rows = np.meshgrid(np.arange(grid.width)+.5, np.arange(grid.height)+.5)
        x, y = grid.affine.c+30*cols, grid.affine.f-30*rows
        lon, lat = Transformer.from_crs(grid.crs, 4326, always_xy=True).transform(x, y)
        return shapely.intersects_xy(wgs84_aoi, lon, lat)
    return final.eligible_pixels(dict(crs=grid.crs, transform=list(grid.affine)[:6],
                                      width=grid.width, height=grid.height), geometry)


def projected_aoi(grid, wgs84_aoi):
    """Densify geographic edges before projection for visualization only."""
    project = Transformer.from_crs(4326, grid.crs, always_xy=True).transform
    return transform(project, shapely.segmentize(wgs84_aoi, .001))


def cell_id(row, col):
    if min(row, col) < 0 or any(int(n) != n for n in (row, col)):
        raise ValueError('Cell indices must be nonnegative integers')
    return f'r{int(row):03d}_c{int(col):03d}'


def pixel_to_cell(grid, rows, cols):
    """Map GLOBAL zero-based integer source indices to stable cell IDs."""
    rows, cols = np.broadcast_arrays(rows, cols)
    if (not np.issubdtype(rows.dtype, np.integer) or not np.issubdtype(cols.dtype, np.integer)
            or np.any(rows < 0) or np.any(cols < 0)
            or np.any(rows >= grid.height) or np.any(cols >= grid.width)):
        raise ValueError('Global source indices must be integers inside the raster domain')
    return np.array([cell_id(r//BLOCK, c//BLOCK) for r, c in zip(rows.flat, cols.flat)]).reshape(rows.shape)


def cells(grid, eligible):
    eligible = np.asarray(eligible)
    if eligible.shape != grid.shape or eligible.dtype != bool:
        raise ValueError('Full-grid Boolean eligibility mask required')
    result = []
    for row in range((grid.height+BLOCK-1)//BLOCK):
        for col in range((grid.width+BLOCK-1)//BLOCK):
            r, c = row*BLOCK, col*BLOCK
            rs, cs = min(r+BLOCK, grid.height), min(c+BLOCK, grid.width)
            count = int(eligible[r:rs, c:cs].sum())
            if not count:
                continue
            west, north = grid.affine.c+30*c, grid.affine.f-30*r
            # Full canonical square, even for a partial source-domain edge block.
            geom = box(west, north-300, west+300, north)
            props = dict(cell_id=cell_id(row, col), cell_row=row, cell_col=col,
                         source_row_start=r, source_col_start=c,
                         source_row_stop=rs, source_col_stop=cs,
                         eligible_pixel_count=count, eligible_area_km2=count*.0009,
                         grid_id=grid.grid_id, source_grid_id=grid.source_grid_id,
                         aoi_version=grid.aoi_version)
            result.append(dict(geometry=mapping(geom), properties=props))
    return result


def select_window(grid, features, *, row, col, height, width):
    """Select intersecting global cells; preserve geometry, IDs and denominators."""
    grid.window(row, col, height, width)
    return [f for f in features if (f['properties']['source_row_start'] < row+height
            and f['properties']['source_row_stop'] > row
            and f['properties']['source_col_start'] < col+width
            and f['properties']['source_col_stop'] > col)]


def check_alignment(dataset, grid, *, row=0, col=0, height=None, width=None):
    expected, height, width = grid.window(row, col, height, width)
    errors = []
    if dataset.crs != CRS.from_user_input(grid.crs):
        errors.append(f'CRS {dataset.crs} != {grid.crs}')
    if not np.allclose(dataset.transform[:6], expected[:6], rtol=0, atol=1e-7):
        errors.append(f'EE affine {list(dataset.transform)[:6]} != {list(expected)[:6]}')
    if (dataset.height, dataset.width) != (height, width):
        errors.append(f'dimensions {dataset.width}x{dataset.height} != {width}x{height}')
    bounds = array_bounds(height, width, expected)
    if not np.allclose(dataset.bounds, bounds, rtol=0, atol=1e-7):
        errors.append(f'bounds {list(dataset.bounds)} != {list(bounds)}')
    if errors:
        raise ValueError('; '.join(errors))


def write_cells(path, grid, features):
    path = Path(path)
    if path.exists():
        raise FileExistsError(f'{path}: preserve existing output; choose a new path')
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = {k: ('str' if isinstance(v, str) else 'float' if isinstance(v, float) else 'int')
              for k, v in features[0]['properties'].items()} if features else None
    if not fields:
        raise ValueError('No eligible cells; refusing empty grid')
    with fiona.open(path, 'w', driver='GPKG', layer='cells', crs=grid.crs,
                    schema=dict(geometry='Polygon', properties=fields)) as output:
        output.writerecords(features)


def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, default=ROOT/'analysis/change/cells.gpkg')
    args = parser.parse_args()
    grid, aoi, _ = load_contract(args.root)
    features = cells(grid, eligible_pixels(grid, aoi))
    sidecar = args.output.with_suffix('.metadata.json')
    if sidecar.exists():
        raise FileExistsError(sidecar)
    write_cells(args.output, grid, features)
    sidecar.write_text(json.dumps(dict(
        generated_at_utc=datetime.now(timezone.utc).isoformat(), implementer='Dayal Gupta',
        workstream='Pulkit Pandey (original assignment); Dayal Gupta Phase 1 takeover',
        grid_id=grid.grid_id, source_grid_id=grid.source_grid_id, aoi_version=grid.aoi_version,
        crs=grid.crs, ee_affine=list(grid.affine)[:6], gdal_geotransform=list(grid.affine.to_gdal()),
        width=grid.width, height=grid.height, bounds=list(array_bounds(*grid.shape, grid.affine)),
        cells=len(features), eligible_pixels=sum(f['properties']['eligible_pixel_count'] for f in features),
        sha256=fingerprint(args.output), source_config_sha256={str(p): fingerprint(args.root/p) for p in
            (Path('config/grid.json'), Path('config/aoi.geojson'), Path('config/classes.csv'))},
        eligibility='gee.prep.final.eligible_pixels inverse WGS84 pixel centres for rectangle',
        acceptance='Dayal delivered contract; teammate acceptance and coverage agreement pending'), indent=2)+'\n')
    print(json.dumps(dict(path=str(args.output.resolve()), grid_id=grid.grid_id, cells=len(features))))


if __name__ == '__main__':
    main()
