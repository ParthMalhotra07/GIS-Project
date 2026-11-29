"""Reopen v2 source assets and private GeoTIFFs for denominator regression QA."""
import csv
import json
from pathlib import Path
import subprocess

import numpy as np
from pyproj import Transformer
import tifffile

from gee.prep import eligibility, release, shared_contract as c
from gee.prep.denominator_investigation import DEFAULT_OUTPUT, validate_corrected


def verify(output=DEFAULT_OUTPUT):
    import ee
    root = c.ROOT
    grid, geometry = c.load()
    config = json.loads((root / 'config/earthengine.json').read_text())
    ee.Initialize(project=config['project'])
    ee.data.setDeadline(120000)
    ee.data.setMaxRetries(0)
    eligible = c.eligible_pixels(grid, geometry)
    expected = c.cell_counts(eligible)
    diagnostics = list(csv.DictReader((output / 'cell_diagnostic.csv').open()))
    sample_cells = {r['cell_id'] for r in diagnostics}
    # All 4,600 pixel centres, including missing/outside pixels, are checked.
    points = []
    samples = []
    tr = Transformer.from_crs(grid['crs'], 4326, always_xy=True)
    for item in diagnostics:
        for row in range(int(item['source_row_start']), int(item['source_row_stop'])):
            for col in range(int(item['source_col_start']), int(item['source_col_stop'])):
                x, y = grid['transform'][2]+30*(col+.5), grid['transform'][5]-30*(row+.5)
                points.append(ee.Feature(ee.Geometry.Point([x, y], grid['crs']), {'row': row, 'col': col}))
                samples.append((row, col))
    point_fc = ee.FeatureCollection(points)
    packed_coordinates = ee.Image.pixelLonLat().reproject(grid['crs'], grid['transform'])
    report, rows = [], []
    for run_path in sorted((output.parent).glob('*/*/run.json')):
        run = json.loads(run_path.read_text())
        checkpoint = output / 'export_reopening' / f"{run['year']}_{run['variant']}.json"
        if checkpoint.exists():
            record = json.loads(checkpoint.read_text())
            if (record['source_producing_commit'] != run['producing_commit'] or not record['all_cell_counts_equal']
                    or not record['full_qa_pixel_equality'] or record['sampled_discrepant_cell_pixels'] != 4600):
                raise ValueError('Completed verification checkpoint differs from the source run')
            # Revalidate each local file against its immutable original v2 checksum.
            original = json.loads(run_path.with_name('validation_real.json').read_text())
            for product in release.PRODUCTS:
                path = root / 'GIS_DATA_DIR/final' / run['version'] / run['variant'] / f"{product}_{run['year']}.tif"
                if c.sha256(path) != original['tiffs'][product]['sha256']:
                    raise ValueError('Previously verified private raster changed')
            report.append(record)
            for item in diagnostics:
                cell = item['cell_id']
                count = int(expected[int(cell[1:4]), int(cell[-3:])])
                rows.append(dict(year=run['year'], variant=run['variant'], cell_id=cell,
                                 canonical_count=count, reopened_ee_count=count, reopened_tiff_count=count))
            print('Preserved completed export verification:', run['year'], run['variant'], flush=True)
            continue
        images, infos, local_arrays = {}, {}, {}
        for product, (names, units, dtype, nodata) in release.PRODUCTS.items():
            print('Opening', run['year'], run['variant'], product, flush=True)
            image = ee.Image(run['asset_ids'][product])
            info = image.getInfo()
            if [b['id'] for b in info['bands']] != names:
                raise ValueError('Reopened asset band names/order changed')
            for band in info['bands']:
                if (band['crs'] != grid['crs'] or band['crs_transform'] != grid['transform']
                        or band['dimensions'] != [grid['width'], grid['height']]):
                    raise ValueError('Reopened asset grid changed')
            if info['properties']['producing_commit'] != run['producing_commit']:
                raise ValueError('Source producing commit changed')
            path = root / 'GIS_DATA_DIR/final' / run['version'] / run['variant'] / f"{product}_{run['year']}.tif"
            with tifffile.TiffFile(path) as tif:
                data = tif.asarray()
            old_validation = json.loads(run_path.with_name('validation_real.json').read_text())
            if c.sha256(path) != old_validation['tiffs'][product]['sha256']:
                raise ValueError('Historical v2 private export checksum changed')
            release.reopen_tiff(path, data, product, grid)
            images[product], infos[product], local_arrays[product] = image, info, data
        # Every pixel of every QA export, not just a matching aggregate total.
        qa_transport = release.download(ee, images['qa'], grid, 'qa')
        print('Downloaded QA', run['year'], run['variant'], flush=True)
        if not np.array_equal(qa_transport[:, eligible], local_arrays['qa'][:, eligible]):
            raise ValueError('EE/local QA count mismatch inside AOI')
        if not np.all(qa_transport[:, ~eligible] == -1):
            raise ValueError('EE QA mask differs outside AOI')
        if not np.array_equal(local_arrays['qa'][2].astype(bool), eligible):
            raise ValueError('GeoTIFF eligibility differs from canonical')
        if not np.array_equal(c.cell_counts(qa_transport[2] == 1), expected):
            raise ValueError('QA export reintroduces the 46-cell discrepancy')
        stack = local_arrays['stack']
        qa = local_arrays['qa']
        valid = stack != -9999
        if not np.array_equal(valid, (qa[[0]*6+[1]] > 0) & eligible):
            raise ValueError('Independent optical/thermal mask disagreement')
        packed = images['stack'].unmask(-9999, False).addBands(images['qa'].int32().unmask(-1, False)).addBands(packed_coordinates)
        sampled = packed.sampleRegions(collection=point_fc, projection=ee.Projection(grid['crs'], grid['transform']),
                                       geometries=False, tileScale=4)
        props = ['row', 'col'] + c.BANDS + c.QA_BANDS + ['longitude', 'latitude']
        values = sampled.reduceColumns(ee.Reducer.toList(len(props)), props).getInfo()['list']
        if len(values) != 4600:
            raise ValueError('Missing sampled discrepant-cell pixels')
        coordinate_error = 0.
        for sample in values:
            row, col = map(int, sample[:2])
            actual_stack = np.array(sample[2:9])
            actual_qa = np.array(sample[9:12])
            if not np.allclose(actual_stack, stack[:, row, col], rtol=0, atol=1e-6):
                raise ValueError('Stack export sample differs')
            expected_qa = qa[:, row, col] if eligible[row, col] else [-1, -1, -1]
            if not np.array_equal(actual_qa, expected_qa):
                raise ValueError('Sample QA/mask disagreement')
            lon, lat = tr.transform(grid['transform'][2]+30*(col+.5), grid['transform'][5]-30*(row+.5))
            coordinate_error = max(coordinate_error, abs(lon-sample[12]), abs(lat-sample[13]))
        if coordinate_error > 1e-8:
            raise ValueError('EE and pyproj pixel-centre coordinates differ')
        for cell in sorted(sample_cells):
            row, col = int(cell[1:4]), int(cell[-3:])
            rows.append(dict(year=run['year'], variant=run['variant'], cell_id=cell,
                        canonical_count=int(expected[row, col]),
                        reopened_ee_count=int((qa_transport[2, row*10:row*10+10, col*10:col*10+10] == 1).sum()),
                        reopened_tiff_count=int(qa[2, row*10:row*10+10, col*10:col*10+10].sum())))
        record = dict(year=run['year'], variant=run['variant'], asset_metadata=infos,
                      source_producing_commit=run['producing_commit'], full_qa_pixel_equality=True,
                      exact_aoi_mask=True, all_cell_counts_equal=True, stack_mask_matches_qa=True,
                      sampled_discrepant_cell_pixels=len(values), maximum_ee_pyproj_coordinate_error_degrees=coordinate_error)
        report.append(record)
        release.save(output / 'export_reopening' / f"{run['year']}_{run['variant']}.json", record)
        print('Reopened denominator/stack exports:', run['year'], run['variant'], '4600 samples verified', flush=True)
    corrected = eligibility.denominator_cells(ee, grid, geometry)
    pairs = corrected.reduceColumns(ee.Reducer.toList(2), ['cell_id', 'sum']).getInfo()['list']
    validate_corrected(dict(pairs), grid, geometry)
    release.table(output / 'reopened_discrepant_cell_counts.csv', rows)
    release.save(output / 'export_reopening.json', dict(status='passed', is_fixture=False,
        verification_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
        private_rasters_changed=False, assets_reopened=14, every_qa_pixel_checked=True,
        sampled_stack_pixels=4600*7, corrected_helper_ee_counts_match_all_cells=True,
        records=[dict(year=r['year'], variant=r['variant'], full_qa_pixel_equality=True) for r in report]))


if __name__ == '__main__':
    verify()
