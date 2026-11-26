"""Reopen the manifest-selected Dayal full-study release and check consumer grids."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import unquote, urlsplit

import numpy as np
import rasterio

from gee.prep import final, pilot


def records(path):
    with path.open(newline='') as source:
        return list(csv.DictReader(source))


def load(path):
    return json.loads(path.read_text())


def key(row):
    return tuple(row[name] for name in ('product', 'year', 'scope', 'version'))


def select_manifest(version):
    rows = records(pilot.ROOT / 'manifests/dayal.csv')
    assert len(rows) == len(set(map(key, rows))), 'Duplicate delivery key'
    for row in rows:
        if row['status'] == 'ready':
            assert all(row[field] and row[field] != 'PENDING' for field in
                       ('asset_uri', 'file_uri', 'relative_path', 'commit', 'grid_id'))
    selected = {(int(r['year']), r['product']): r for r in rows
                if r['scope'] == 'final' and r['version'] == version and r['status'] == 'ready'}
    assert set(selected) == {(y, p) for y in final.SENSORS for p in final.SCHEMA}
    return selected


def local_paths(row, data_dir):
    relative = Path(row['relative_path'])
    expected = Path('final') / row['version'] / f"{row['product']}_{row['year']}.tif"
    assert relative == expected
    uri = urlsplit(row['file_uri'])
    assert uri.scheme == 'file' and not uri.netloc
    reference = Path(unquote(uri.path))
    assert reference.is_absolute() and reference.parts[-len(relative.parts):] == relative.parts
    return data_dir / relative, reference


def audit_year(ee, version, year, selected, data_dir, grid, eligible, coverage, source_table):
    evidence = final.RESULTS / version / str(year)
    run = load(evidence / 'run.json')
    previous = load(evidence / 'validation_real.json')
    scenes = load(evidence / 'scenes.json')
    scope = lambda row: (row['year'], row['scope'], row['version']) == (str(year), 'final', version)
    relevant = [row for row in source_table if scope(row)]
    assert {row['LANDSAT_PRODUCT_ID'] for row in relevant} == {s['LANDSAT_PRODUCT_ID'] for s in scenes}
    assert len(relevant) == len(scenes) == run['scene_count']
    for row in relevant:
        assert row['producing_commit'] == run['producing_commit']
        assert run['dates'][0] <= row['acquisition_utc'][:10] < run['dates'][1]
        assert row['PROCESSING_LEVEL'] == 'L2SP'
    assert Counter(r['SPACECRAFT_ID'] for r in relevant) == run['sensors']
    assert set(run['sensors']) == {'LANDSAT_' + str(int(sensor[-2:])) for sensor in final.SENSORS[year]}
    assert run['dates'] == final.season(year, grid)
    subprocess.run(['git', 'cat-file', '-e', run['producing_commit'] + '^{commit}'],
                   cwd=pilot.ROOT, check=True)
    assert {t['id'] for t in load(evidence / 'tasks.json') if t['state'] == 'COMPLETED'} == set(run['tasks'].values())

    products, images, pixels, masks = [], {}, {}, {}
    for product, (names, units, dtype, nodata) in final.SCHEMA.items():
        row = selected[year, product]
        assert row['asset_uri'] == run['asset_ids'][product] and row['commit'] == run['producing_commit']
        assert row['grid_id'] == grid['grid_id'] and row['crs'] == grid['crs']
        assert row['band_order'].split(',') == names
        assert row['units'] == ('reflectance (1-6); kelvin (7)' if product == 'stack' else 'observations')
        assert row['nodata'] == ('-9999' if product == 'stack' else 'none; zero=no observations; AOI mask')
        resolved = dict(run, asset_ids={product: row['asset_uri']})
        images[product], _ = final.reopen_asset(ee, product, resolved, grid)
        local, publisher = local_paths(row, data_dir)
        with rasterio.open(local) as ds:
            pilot.check_grid(pilot.metadata(ds), grid, grid)
            assert ds.descriptions == tuple(names) and ds.dtypes == (dtype,) * len(names)
            assert ds.nodata == nodata and [ds.tags(i)['units'] for i in ds.indexes] == units
            pixels[product], masks[product] = ds.read(), ds.read_masks() > 0
        assert hashlib.sha256(local.read_bytes()).hexdigest() == previous['checksums'][local.name]
        products.append(dict(product=product, year=year, scope='final', version=version,
                             status='verified', asset_uri=row['asset_uri'], local_path=str(local),
                             publisher_path=str(publisher), producing_commit=row['commit'],
                             checks='EE metadata/sample/masks; TIFF metadata/masks/checksum; coverage/provenance',
                             remaining_issue='teammate access pending'))

    stack, qa = pixels['stack'], pixels['qa']
    valid = masks['stack']
    expected = (qa[[0] * 6 + [1]] > 0) & eligible
    assert np.array_equal(valid, expected) and np.array_equal(valid, stack != -9999)
    assert np.array_equal(masks['qa'], np.broadcast_to(eligible, qa.shape))
    assert (qa[:, ~eligible] == 0).all() and (qa <= len(scenes)).all()
    assert np.isfinite(stack[valid]).all()
    count = int(eligible.sum())
    fraction = int(valid.all(axis=0).sum()) / count
    assert all(float(selected[year, p]['valid_fraction']) == fraction for p in final.SCHEMA)
    counts = dict(zip(pilot.BANDS + ['joint_optical'] + final.QA,
                      [int(m.sum()) for m in valid] + [int(valid[:6].all(axis=0).sum())]
                      + [int((q > 0).sum()) for q in qa]))
    matching = [r for r in coverage if scope(r)]
    assert len(matching) == len(counts)
    for row in matching:
        assert row['producing_commit'] == run['producing_commit']
        assert int(row['valid_pixels']) == counts[row['band']]
        assert int(row['eligible_pixels']) == count
        assert float(row['valid_fraction']) == counts[row['band']] / count

    # The combined reducer visits 16 bands on the declared grid.
    budget = grid['width'] * grid['height'] * (2 * len(pilot.BANDS) + len(final.QA))
    reduction = dict(crs=grid['crs'], crsTransform=grid['transform'], maxPixels=budget)
    ee_stack, ee_qa = images['stack'], images['qa']
    checks = pilot.qa_validity_difference(ee_stack, ee_qa).addBands(
        ee_qa.mask().gt(0).unmask(0, False).rename(['qa_opt_mask', 'qa_temp_mask'])).addBands(
        ee_stack.eq(-9999).rename([f'{name}_sentinel' for name in pilot.BANDS]))
    totals = checks.reduceRegion(ee.Reducer.sum().unweighted(),
        ee.Geometry.Rectangle(grid['bounds'], grid['crs'], False), **reduction).getInfo()
    assert all(totals[name] == 0 and totals[f'{name}_sentinel'] in (0, None) for name in pilot.BANDS)
    assert totals['qa_opt_mask'] == totals['qa_temp_mask'] == count
    site = previous['samples'][0]
    sample = ee_stack.unmask(-9999, False).addBands(ee_qa.unmask(0, False)).reduceRegion(
        ee.Reducer.first(), ee.Geometry.Point([float(site['lon']), float(site['lat'])]), **reduction).getInfo()
    row, col = site['row'], site['col']
    assert np.allclose([sample[b] for b in pilot.BANDS], stack[:, row, col], atol=1e-6, rtol=1e-6)
    assert [sample[b] for b in final.QA] == qa[:, row, col].tolist()
    from gee.thermal.derive_env import derive_env
    derived, output_masks = derive_env(dict(zip(pilot.BANDS, stack)), dict(zip(pilot.BANDS, valid)))
    assert np.array_equal(output_masks['lst_c'], valid[6])
    assert np.allclose(derived['lst_c'][valid[6]], stack[6][valid[6]] - 273.15, atol=3e-5, rtol=0)
    assert stack[:6].shape[0] == 6
    return products, dict(year=year, scene_count=len(scenes), sensors=run['sensors'],
                          season=run['dates'], coverage_counts=counts, eligible=count,
                          daylight_sample=sample, ee_mask_totals=totals,
                          navya_celsius_at_sample=float(derived['lst_c'][row,col]))


def consumer_grids(ee, grid):
    rows = []
    for owner, version in [('parth', 'aligned_v4'), ('navya', 'final')]:
        manifest = records(pilot.ROOT / f'manifests/{owner}.csv')
        selected = [r for r in manifest if r['scope'] == 'final' and r['version'] == version]
        assert {int(r['year']) for r in selected} == set(final.SENSORS) and len(selected) == 5
        for row in selected:
            entry = dict(owner=owner, year=int(row['year']), asset_uri=row['asset_uri'],
                         file_uri=row['file_uri'], local_tiff_status='Drive reference; not reopened')
            try:
                bands = ee.Image(row['asset_uri']).getInfo()['bands']
                entry['bands'] = [{k: b[k] for k in ('id', 'crs', 'crs_transform', 'dimensions')} for b in bands]
                for band in entry['bands']:
                    a, b, c, d, e, f = band['crs_transform']
                    width, height = band['dimensions']
                    assert b == d == 0 and a > 0 and e < 0
                    band['bounds'] = [c, f + e * height, c + a * width, f]
                entry['aligned'] = all(b['crs'] == grid['crs'] and b['crs_transform'] == grid['transform']
                    and b['dimensions'] == [grid['width'], grid['height']] and b['bounds'] == grid['bounds']
                    for b in entry['bands'])
            except Exception as exc:
                entry['check_error'] = str(exc)
            rows.append(entry)
    return rows


def main():
    import ee
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', default='v1')
    parser.add_argument('--data-dir', type=Path, default=Path(os.getenv('GIS_DATA_DIR', pilot.ROOT / 'GIS_DATA_DIR')))
    parser.add_argument('--output', type=Path, default=pilot.RESULTS / 'phase4')
    args = parser.parse_args()
    selected = select_manifest(args.version)
    grid, geometry = final.production_contract()
    eligible = final.eligible_pixels(grid, geometry)
    config = load(pilot.ROOT / 'config/earthengine.json')
    ee.Initialize(project=config['project'])
    coverage, scenes = [records(pilot.RESULTS / f'{name}.csv') for name in ('coverage', 'scenes')]
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(audit_year, ee, args.version, year, selected, args.data_dir.resolve(),
                            grid, eligible, coverage, scenes) for year in final.SENSORS]
        consumers = pool.submit(consumer_grids, ee, grid)
        details = [job.result() for job in jobs]
        consumer_records = consumers.result()
    rows = [row for products, _ in details for row in products]
    args.output.mkdir(parents=True, exist_ok=True)
    pilot.table(args.output / 'delivery_audit.csv', list(rows[0]), rows)
    pilot.save(args.output / 'delivery_audit.json', dict(
        checked_utc=datetime.now(timezone.utc).isoformat(), version=args.version,
        credentials='Dayal local Earth Engine OAuth', years=[detail for _, detail in details],
        consumer_grids=consumer_records, teammate_access='pending under teammate accounts'))
    print(f'Verified {len(rows)} manifest-selected Earth Engine assets and GeoTIFFs.')


if __name__ == '__main__':
    main()
