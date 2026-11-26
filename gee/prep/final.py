"""Export and verify versioned five-year Dayal full-study Landsat products."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import time
import urllib.request
from urllib.parse import parse_qs, urlsplit
import zipfile

from affine import Affine
import numpy as np
from pyproj import Transformer
import rasterio

from gee.prep import pilot
from gee.prep.phase2 import merge_records

SENSORS = {2005: ('LT05',), 2010: ('LT05',), 2015: ('LC08',),
           2020: ('LC08',), 2025: ('LC08', 'LC09')}
ADAPTERS = {
    'LT05': (['SR_B1', 'SR_B2', 'SR_B3', 'SR_B4', 'SR_B5', 'SR_B7'], 'ST_B6', 59),
    'LC08': (pilot.SR, 'ST_B10', 63),
    'LC09': (pilot.SR, 'ST_B10', 63),
}
QA = ['n_opt', 'n_temp']
SCHEMA = {'stack': (pilot.BANDS, pilot.UNITS, 'float32', -9999),
          'qa': (QA, ['observations'] * 2, 'uint16', None)}
RESULTS = pilot.RESULTS / 'phase3'


def production_contract():
    grid, aoi = pilot.contract()
    assert all(grid[key] == grid['full_grid'][key]
               for key in ('transform', 'bounds', 'width', 'height'))
    return grid, aoi['features'][0]['geometry']


def bbox(geometry):
    ring, = geometry['coordinates']
    x, y = zip(*ring)
    bounds = min(x), min(y), max(x), max(y)
    west, south, east, north = bounds
    assert geometry['type'] == 'Polygon' and len(ring) == 5 and ring[0] == ring[-1]
    assert set(map(tuple, ring)) == {(west, south), (west, north), (east, south), (east, north)}
    return bounds


def season(year, grid):
    if year not in SENSORS:
        raise ValueError(f'Unsupported year: {year}')
    dates = grid['season']
    return [f"{year}-{dates[key][5:]}" for key in ('start_inclusive', 'end_exclusive')]


def observations(ee, sensor, aoi, dates):
    return (ee.ImageCollection(f'LANDSAT/{sensor}/C02/T1_L2')
            .filterBounds(aoi).filterDate(*dates)
            .filter(ee.Filter.eq('PROCESSING_LEVEL', 'L2SP')))


def merged(collections):
    first, *rest = collections
    for collection in rest:
        first = first.merge(collection)
    return first.sort('system:time_start')


def prepare(ee, image, sensor):
    sr, st, bits = ADAPTERS[sensor]
    return pilot.scale_observation(pilot.mask_observation(image, ee, sr, st, bits), ee, sr, st)


def ee_eligible(ee, grid, geometry):
    west, south, east, north = bbox(geometry)
    coords = ee.Image.pixelLonLat().reproject(grid['crs'], grid['transform'])
    lon, lat = coords.select('longitude'), coords.select('latitude')
    return lon.gte(west).And(lon.lte(east)).And(lat.gte(south)).And(lat.lte(north))


def eligible_pixels(grid, geometry):
    west, south, east, north = bbox(geometry)
    dx, _, x, _, dy, y = grid['transform']
    xx, yy = np.meshgrid(x + dx * (np.arange(grid['width']) + .5),
                         y + dy * (np.arange(grid['height']) + .5))
    lon, lat = Transformer.from_crs(grid['crs'], 4326, always_xy=True).transform(xx, yy)
    return (lon >= west) & (lon <= east) & (lat >= south) & (lat <= north)


def export_metadata(run, product):
    bands, units, _, _ = SCHEMA[product]
    return dict(producing_commit=run['producing_commit'], grid_id=run['grid_id'],
                aoi_version=run['aoi_version'], year=run['year'], scope='final',
                version=run['version'], source_scene_count=run['scene_count'],
                start_inclusive=run['dates'][0], end_exclusive=run['dates'][1],
                sensors_json=json.dumps(run['sensors'], sort_keys=True),
                band_order_json=json.dumps(bands), band_units_json=json.dumps(units),
                export_region_edge_inset_m=1)


def listing(ee, parent):
    while True:
        result = ee.data.listAssets(parent)
        yield from result.get('assets', [])
        token = result.get('nextPageToken')
        if not token:
            return
        parent = {**parent, 'pageToken': token}


def task_matches(task, ids, descriptions):
    destinations = set(task.get('destination_uris', []))
    for uri in tuple(destinations):
        destinations.update(parse_qs(urlsplit(uri).query).get('asset', []))
    return task.get('description') in descriptions or bool(destinations.intersection(ids))


def submit(ee, args, grid, geometry, config, results):
    commit = pilot.clean_commit()
    root = config['asset_root']
    parent = f"{root}/final/{args.version}"
    if any((results / str(year) / 'run.json').exists() for year in args.years):
        raise RuntimeError('Run record already exists. Use monitor/verify, or a new version for corrections.')
    folders = {asset['name'] for asset in listing(ee, {'parent': f'{root}/final'})}
    existing = ({a['name'] for a in listing(ee, {'parent': parent})}
                if parent in folders else set())
    tasks = [task.status() for task in ee.batch.Task.list()]
    aoi = ee.Geometry(geometry, None, False)
    mask = ee_eligible(ee, grid, geometry)
    west, south, east, north = grid['bounds']
    region = ee.Geometry.Rectangle([west + 1, south + 1, east - 1, north - 1], grid['crs'], False)
    expected = int(eligible_pixels(grid, geometry).sum())
    observed = mask.reduceRegion(ee.Reducer.sum().unweighted(), region,
                                 crs=grid['crs'], crsTransform=grid['transform'],
                                 maxPixels=10_000_000).getInfo()['longitude']
    assert observed == expected, f'EE/local AOI center-count mismatch: {observed} != {expected}'
    jobs = []
    for year in args.years:
        ids = {product: f'{parent}/{product}_{year}' for product in SCHEMA}
        descriptions = {product: f'dayal_final_{args.version}_{product}_{year}_asset' for product in SCHEMA}
        matches = [t for t in tasks if task_matches(t, ids.values(), descriptions.values())]
        if set(ids.values()) & existing or matches:
            raise RuntimeError(f'Matching assets/tasks exist for {year}; inspect before submission: {matches}')
        dates = season(year, grid)
        raw = {sensor: observations(ee, sensor, aoi, dates) for sensor in SENSORS[year]}
        source = merged(list(raw.values()))
        count = source.size().getInfo()
        pilot.assert_nonempty(count)
        scenes = pilot.source_metadata(ee, source, count).getInfo()
        sensors = dict(Counter(s['SPACECRAFT_ID'] for s in scenes))
        assert set(sensors) == {'LANDSAT_' + str(int(k[-2:])) for k in raw}, sensors
        prepared = merged([collection.map(lambda image: prepare(ee, image, sensor))
                           for sensor, collection in raw.items()])
        images = {
            'stack': prepared.median().select(pilot.BANDS).float().updateMask(mask),
            'qa': prepared.select(['blue', 'lst_k']).count().rename(QA)
            .unmask(0, False).uint16().updateMask(mask),
        }
        run = dict(year=year, scope='final', version=args.version, project=config['project'],
                   dates=dates, producing_commit=commit, grid_id=grid['grid_id'],
                   aoi_version=grid['aoi_version'], scene_count=count, sensors=sensors,
                   asset_ids=ids, tasks={}, eligible_pixels=expected)
        jobs.append((run, scenes, images, descriptions))
    pilot.save(results / 'inventory.json', dict(existing=sorted(existing), tasks=tasks,
                                               local_and_ee_eligible_pixels=expected))
    if parent not in folders:
        ee.data.createAsset({'type': 'FOLDER'}, parent)
    for run, scenes, images, descriptions in jobs:
        evidence = results / str(run['year'])
        pilot.save(evidence / 'run.json', run)
        pilot.save(evidence / 'scenes.json', scenes)
        for product, image in images.items():
            task = ee.batch.Export.image.toAsset(
                image=image.set(export_metadata(run, product)), description=descriptions[product],
                assetId=run['asset_ids'][product], region=region, crs=grid['crs'],
                crsTransform=grid['transform'], maxPixels=10_000_000,
                pyramidingPolicy={'.default': 'sample'})
            task.start()
            run['tasks'][product] = task.id
            pilot.save(evidence / 'run.json', run)
            print(run['year'], product, task.id, flush=True)


def monitor(ee, args, results):
    runs = [json.loads((results / str(year) / 'run.json').read_text()) for year in args.years]
    while True:
        statuses = []
        for run in runs:
            assert set(run['tasks']) == set(SCHEMA), f"Partial submission for {run['year']}"
            year_status = ee.data.getTaskStatus(list(run['tasks'].values()))
            pilot.save(results / str(run['year']) / 'tasks.json', year_status)
            statuses.extend(year_status)
        print([(t['id'], t['state']) for t in statuses], flush=True)
        if all(t['state'] in ('COMPLETED', 'FAILED', 'CANCELLED') for t in statuses):
            if any(t['state'] != 'COMPLETED' for t in statuses):
                raise RuntimeError('Export failure; inspect per-year tasks.json')
            return
        time.sleep(25)


def download_tile(image, grid, row, height, fill, dtype, names):
    transform = list(grid['transform'])
    transform[5] += row * transform[4]
    url = image.cast({band: dtype for band in names}).unmask(fill, False)
    url = url.getDownloadURL(dict(crs=grid['crs'], crs_transform=transform,
                                  dimensions=[grid['width'], height],
                                  format='ZIPPED_GEO_TIFF', filePerBand=False))
    with urllib.request.urlopen(url, timeout=120) as response:
        payload = response.read()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        entry, = [name for name in archive.namelist() if name.endswith('.tif')]
        with rasterio.MemoryFile(archive.read(entry)) as mem, mem.open() as src:
            assert str(src.crs) == grid['crs']
            assert list(src.transform)[:6] == transform
            assert (src.width, src.height) == (grid['width'], height)
            return src.read()


def reopen_asset(ee, product, run, grid):
    image = ee.Image(run['asset_ids'][product])
    info = image.getInfo()
    expected = export_metadata(run, product)
    assert all(info['properties'].get(k) == v for k, v in expected.items()), info['properties']
    names, _, dtype, _ = SCHEMA[product]
    assert [band['id'] for band in info['bands']] == names
    for band in info['bands']:
        assert band['crs'] == grid['crs'] and band['crs_transform'] == grid['transform']
        assert band['dimensions'] == [grid['width'], grid['height']]
        data_type = band['data_type']
        if dtype == 'float32':
            assert data_type['precision'] == 'float', data_type
        else:
            assert (data_type['precision'], data_type['min'], data_type['max']) == ('int', 0, 65535)
    return image, info


def write_tiff(path, array, product, grid, eligible):
    names, units, dtype, nodata = SCHEMA[product]
    if path.exists():
        return
    temp = path.with_suffix('.partial.tif')
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
        with rasterio.open(temp, 'w', driver='GTiff', count=len(names), dtype=dtype,
                           nodata=nodata, crs=grid['crs'], transform=Affine(*grid['transform']),
                           width=grid['width'], height=grid['height'], compress='deflate', tiled=True) as dst:
            dst.write(array)
            for i, (band, unit) in enumerate(zip(names, units), 1):
                dst.set_band_description(i, band)
                dst.update_tags(i, units=unit)
            if product == 'qa':
                dst.write_mask(eligible.astype('uint8') * 255)
    temp.rename(path)


def verify(ee, directory, evidence, grid, geometry):
    run = json.loads((evidence / 'run.json').read_text())
    year = run['year']
    assert run['dates'] == season(year, grid) and run['grid_id'] == grid['grid_id']
    eligible = eligible_pixels(grid, geometry)
    count = int(eligible.sum())
    assert count == run['eligible_pixels']
    directory.mkdir(parents=True, exist_ok=True)
    images, infos, arrays, metadata = {}, {}, {}, {}
    for product, (names, units, dtype, nodata) in SCHEMA.items():
        image, infos[product] = reopen_asset(ee, product, run, grid)
        images[product] = image
        # QA sentinel -1 is transport-only. It lets us check the exact EE mask
        # against independently inverse-projected pixel centers, including gaps.
        fill, transport = (-9999, 'float') if product == 'stack' else (-1, 'int32')
        tiles = [download_tile(image, grid, row, min(250, grid['height'] - row), fill, transport, names)
                 for row in range(0, grid['height'], 250)]
        data = np.concatenate(tiles, axis=1)
        if product == 'qa':
            assert np.all(data[:, ~eligible] == -1) and np.all(data[:, eligible] >= 0), 'QA footprint mismatch'
            assert np.all(data[:, eligible] <= run['scene_count'])
            data[:, ~eligible] = 0
        arrays[product] = data.astype(dtype, copy=False)

    stack, qa = arrays['stack'], arrays['qa']
    valid = stack != -9999
    expected = (qa[[0] * 6 + [1]] > 0) & eligible
    assert np.array_equal(valid, expected), 'Stack validity differs from QA counts'
    assert np.isfinite(stack[valid]).all()
    assert ((stack[6][valid[6]] >= 149) & (stack[6][valid[6]] <= 373)).all()
    region = ee.Geometry.Rectangle(grid['bounds'], grid['crs'], False)
    reduction = dict(geometry=region, crs=grid['crs'], crsTransform=grid['transform'], maxPixels=10_000_000)
    bad = images['stack'].eq(-9999).reduceRegion(ee.Reducer.sum().unweighted(), **reduction).getInfo()
    assert set(bad) == set(pilot.BANDS) and all(v in (0, None) for v in bad.values()), bad
    difference = pilot.qa_validity_difference(images['stack'], images['qa']).reduceRegion(
        ee.Reducer.sum().unweighted(), **reduction).getInfo()
    assert set(difference) == set(pilot.BANDS) and all(v == 0 for v in difference.values()), difference
    for product, (names, units, dtype, nodata) in SCHEMA.items():
        path = directory / f'{product}_{year}.tif'
        write_tiff(path, arrays[product], product, grid, eligible)
        with rasterio.open(path) as ds:
            metadata[product] = pilot.metadata(ds)
            pilot.check_grid(metadata[product], grid, grid)
            assert ds.descriptions == tuple(names) and ds.dtypes == (dtype,) * len(names)
            assert ds.nodata == nodata
            assert [ds.tags(i)['units'] for i in ds.indexes] == units
            assert np.array_equal(ds.read(), arrays[product]), f'Existing TIFF differs: {path}'
            assert np.array_equal(ds.read_masks() > 0,
                                  valid if product == 'stack' else np.broadcast_to(eligible, qa.shape))

    coverage = []
    stats = {}
    for product, names, masks in [('stack', pilot.BANDS + ['joint_optical'], list(valid) + [valid[:6].all(axis=0)]),
                                  ('qa', QA, qa > 0)]:
        for name, mask in zip(names, masks):
            n = int(mask.sum())
            coverage.append(dict(product=product, band=name, eligible_pixels=count, valid_pixels=n,
                                 valid_fraction=n / count, evidence='real_reopened_geotiff'))
    for band, values, mask in zip(pilot.BANDS, stack, valid):
        sample = values[mask]
        edges = np.linspace(270, 350, 41) if band == 'lst_k' else np.linspace(-.2, 1.7, 39)
        stats[band] = dict(percentile_0_2_50_98_100=np.percentile(sample, [0, 2, 50, 98, 100]).tolist() if sample.size else [],
                           histogram_edges=edges.tolist(), histogram_counts=np.histogram(sample, edges)[0].tolist(),
                           histogram_under=int((sample < edges[0]).sum()), histogram_over=int((sample > edges[-1]).sum()))
    transformer = Transformer.from_crs(4326, grid['crs'], always_xy=True)
    samples = []
    with (pilot.ROOT / 'config/pilot_samples.csv').open() as sites:
        for site in csv.DictReader(sites):
            x, y = transformer.transform(float(site['lon']), float(site['lat']))
            col, row = map(int, ~Affine(*grid['transform']) * (x, y))
            assert 0 <= row < grid['height'] and 0 <= col < grid['width'] and eligible[row, col]
            samples.append(dict(site, row=row, col=col, values=dict(zip(pilot.BANDS, [
                float(v) if v != -9999 else None for v in stack[:, row, col]])),
                counts=dict(zip(QA, map(int, qa[:, row, col])))))
    record = dict(year=year, validated_utc=datetime.now(timezone.utc).isoformat(), assets=infos,
                  tiffs=metadata, directory=str(directory.resolve()), coverage=coverage,
                  aggregate_valid_fraction=float(valid.all(axis=0).sum() / count), distributions=stats,
                  qa_histograms={name: np.bincount(q[eligible]).tolist() for name, q in zip(QA, qa)},
                  optical_without_thermal=int((valid[0] & ~valid[6]).sum()),
                  thermal_without_optical=int((valid[6] & ~valid[0]).sum()),
                  outside_aoi_pixels=int(eligible.size - count), ee_valid_sentinel_counts=bad,
                  ee_mask_qa_disagreements=difference, samples=samples,
                  credentials='Dayal local Earth Engine OAuth', consumer_access='pending for final assets',
                  checksums=pilot.raster_checksums(directory, year), producing_commit=run['producing_commit'])
    pilot.save(evidence / 'validation_real.json', record)
    print(year, 'reopened and validated', flush=True)


def publish_evidence(args, results):
    for year in args.years:
        directory = results / str(year)
        run = json.loads((directory / 'run.json').read_text())
        context = {key: run[key] for key in ('year', 'scope', 'version', 'producing_commit')}
        scenes = json.loads((directory / 'scenes.json').read_text())
        merge_records(pilot.RESULTS / 'scenes.csv', [
            dict(scene, **context, acquisition_utc=datetime.fromtimestamp(
                scene['system:time_start'] / 1000, timezone.utc).isoformat()) for scene in scenes],
            ['system:index', 'year', 'scope', 'version'])
        validated = directory / 'validation_real.json'
        record = json.loads(validated.read_text()) if validated.exists() else None
        statuses = directory / 'tasks.json'
        failed = statuses.exists() and any(t['state'] in ('FAILED', 'CANCELLED')
                                           for t in json.loads(statuses.read_text()))
        if record:
            assert record['producing_commit'] == run['producing_commit']
            merge_records(pilot.RESULTS / 'coverage.csv', [
                dict(row, **context) for row in record['coverage']],
                ['product', 'band', 'year', 'scope', 'version'])
        rows = []
        for product, (names, _, _, nodata) in SCHEMA.items():
            filename = f'{product}_{year}.tif'
            rows.append(dict(product=product, year=year, scope='final', version=args.version,
                grid_id=run['grid_id'], crs='EPSG:32643', band_order=','.join(names),
                units='reflectance (1-6); kelvin (7)' if product == 'stack' else 'observations',
                nodata=nodata if nodata is not None else 'none; zero=no observations; AOI mask',
                valid_fraction=record['aggregate_valid_fraction'] if record else 'PENDING',
                asset_uri=run['asset_ids'][product] if record else 'PENDING',
                file_uri=(Path(record['directory']) / filename).as_uri() if record else 'PENDING',
                relative_path=f'final/{args.version}/{filename}' if record else 'PENDING',
                commit=run['producing_commit'], status='ready' if record else 'failed' if failed else 'pending'))
        merge_records(pilot.ROOT / 'manifests/dayal.csv', rows, ['product', 'year', 'scope', 'version'])


def main():
    import ee
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['submit', 'monitor', 'verify', 'publish-evidence'])
    parser.add_argument('--years', nargs='+', type=int, choices=SENSORS, default=list(SENSORS))
    parser.add_argument('--version', default='v1')
    parser.add_argument('--data-dir', type=Path, default=Path(os.getenv('GIS_DATA_DIR', pilot.ROOT / 'GIS_DATA_DIR')))
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.version):
        parser.error('Version must be one path component')
    if len(set(args.years)) != len(args.years):
        parser.error('Each year may appear once')
    results = RESULTS / args.version
    if args.action == 'publish-evidence':
        publish_evidence(args, results)
        return
    grid, geometry = production_contract()
    config = json.loads((pilot.ROOT / 'config/earthengine.json').read_text())
    ee.Initialize(project=config['project'])
    if args.action == 'submit':
        submit(ee, args, grid, geometry, config, results)
    elif args.action == 'monitor':
        monitor(ee, args, results)
    else:
        for year in args.years:
            verify(ee, args.data_dir / 'final' / args.version, results / str(year), grid, geometry)


if __name__ == '__main__':
    main()
