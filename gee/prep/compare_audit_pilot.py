"""Compare a newly exported and validated 2020 audit pilot with ready pilot v2."""
import argparse
import json
import os
from pathlib import Path

import numpy as np
import rasterio

from gee.prep import audit_delivery, pilot

YEAR = 2020
ATOL = 1e-6
RTOL = 1e-7


def compare(evidence, data_dir):
    run = audit_delivery.load(evidence / 'run.json')
    validation = audit_delivery.load(evidence / 'validation_real.json')
    assert run['year'] == YEAR and run['version'] != 'v2'
    assert validation['producing_commit'] == run['producing_commit']
    original = pilot.RESULTS / 'phase2' / str(YEAR)
    original_run = audit_delivery.load(original / 'run.json')
    original_validation = audit_delivery.load(original / 'validation_real.json')
    manifest = audit_delivery.records(pilot.ROOT / 'manifests/dayal.csv')
    delivered = {r['product']: r for r in manifest if
                 (r['year'], r['scope'], r['version'], r['status']) == (str(YEAR), 'pilot', 'v2', 'ready')}
    assert set(delivered) == {'stack', 'qa'}
    assert all(run['asset_ids'][p] != r['asset_uri'] == original_run['asset_ids'][p]
               for p, r in delivered.items())
    tasks = audit_delivery.load(evidence / 'tasks.json')
    assert {t['id'] for t in tasks if t['state'] == 'COMPLETED'} == set(run['tasks'].values())
    baseline = audit_delivery.records(original / 'scenes.csv')
    rebuilt = audit_delivery.records(evidence / 'scenes.csv')
    assert baseline == rebuilt, 'Scene inventory changed; review source differences'
    assert validation['coverage'] == original_validation['coverage'], 'Coverage changed'
    grid, _ = pilot.contract()
    results = {}
    for product, row in delivered.items():
        source = data_dir / row['relative_path']
        target = Path(validation['directory']) / f'{product}_{YEAR}.tif'
        assert pilot.raster_checksums(source.parent, YEAR) == audit_delivery.load(original / 'checksums.json')
        with rasterio.open(source) as baseline_tiff, rasterio.open(target) as audit_tiff:
            for opened in (baseline_tiff, audit_tiff):
                pilot.check_grid(pilot.metadata(opened), grid, grid['pilot_grid'])
            assert pilot.metadata(baseline_tiff) == pilot.metadata(audit_tiff)
            assert all(baseline_tiff.tags(i) == audit_tiff.tags(i) for i in baseline_tiff.indexes)
            expected, actual = baseline_tiff.read(), audit_tiff.read()
            masks = baseline_tiff.read_masks() > 0
            assert np.array_equal(masks, audit_tiff.read_masks() > 0)
            if product == 'qa':
                assert np.array_equal(expected, actual)
            else:
                assert np.allclose(expected[masks], actual[masks], atol=ATOL, rtol=RTOL)
            results[product] = dict(baseline_asset=row['asset_uri'], audit_asset=run['asset_ids'][product],
                                    mask_equal=True, max_absolute_difference=float(
                                        np.max(np.abs(expected.astype('float64') - actual))),
                                    all_values_exact=bool(np.array_equal(expected, actual)))
    assert len(original_validation['samples']) == len(validation['samples'])
    for expected, actual in zip(original_validation['samples'], validation['samples']):
        assert expected['site_id'] == actual['site_id'] and expected['band'] == actual['band']
        assert expected['valid'] == actual['valid']
        assert expected['n_opt'] == actual['n_opt'] and expected['n_temp'] == actual['n_temp']
        if actual['valid']:
            assert np.isclose(actual['value'], expected['value'], atol=ATOL, rtol=RTOL)
    return dict(year=YEAR, baseline_commit=original_run['producing_commit'],
                isolated_checkout_commit=run['producing_commit'], version=run['version'],
                task_ids=run['tasks'], scene_count=len(rebuilt), identical_scene_inventory=True,
                coverage=validation['coverage'], representative_band_comparisons=len(validation['samples']),
                absolute_tolerance=ATOL, relative_tolerance=RTOL, products=results,
                credentials=validation['credential_context'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('--data-dir', type=Path,
                        default=Path(os.getenv('GIS_DATA_DIR', pilot.ROOT / 'GIS_DATA_DIR')))
    parser.add_argument('--output', type=Path, default=pilot.RESULTS / 'phase4/pilot_comparison.json')
    args = parser.parse_args()
    pilot.save(args.output, compare(args.evidence, args.data_dir))
    print(json.dumps(audit_delivery.load(args.output)['products'], indent=2))


if __name__ == '__main__':
    main()
