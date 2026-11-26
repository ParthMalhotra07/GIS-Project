"""Synthetic sensor and production contract checks, separate from real evidence."""
from collections import Counter

import pytest

from gee.prep import final, pilot
from tests.prep.fake_ee import EE, Image


@pytest.mark.parametrize(('sensor', 'optical', 'thermal'), [
    ('LT05', [1, 2, 3, 4, 5, 7], 'ST_B6'),
    ('LC08', [2, 3, 4, 5, 6, 7], 'ST_B10'),
    ('LC09', [2, 3, 4, 5, 6, 7], 'ST_B10'),
])
def test_adapter(sensor, optical, thermal):
    raw = {f'SR_B{band}': 7000 + 100 * band for band in range(1, 8)}
    raw.update({thermal: 45000, 'QA_PIXEL': 128, 'QA_RADSAT': 0})
    image = final.prepare(EE, Image(raw), sensor)
    assert list(image.v) == pilot.BANDS and all(image.m.values())
    assert list(image.v.values()) == pytest.approx([
        (7000 + 100 * band) * .0000275 - .2 for band in optical
    ] + [45000 * .00341802 + 149])
    for bit in range(6):
        screened = final.prepare(EE, Image(dict(raw, QA_PIXEL=1 << bit)), sensor)
        assert all(screened.m.values()) == (sensor == 'LT05' and bit == 2)
    assert not any(final.prepare(EE, Image(dict(raw, QA_RADSAT=1)), sensor).m.values())
    no_thermal = final.prepare(EE, Image(dict(raw, **{thermal: 0})), sensor)
    assert all(no_thermal.m[b] for b in pilot.OPT) and not no_thermal.m['lst_k']
    no_optical = final.prepare(EE, Image(dict(raw, **{f'SR_B{optical[0]}': 0})), sensor)
    assert not any(no_optical.m[b] for b in pilot.OPT) and no_optical.m['lst_k']


def test_both_2025_collections_contribute():
    class SyntheticCollection:
        def __init__(self, scenes):
            self.scenes = scenes

        def merge(self, other):
            return SyntheticCollection(self.scenes + other.scenes)

        def sort(self, key):
            assert key == 'system:time_start'
            return SyntheticCollection(sorted(self.scenes))

    by_sensor = {'LC08': [(2, 'LC08'), (4, 'LC08')], 'LC09': [(1, 'LC09')]}
    merged = final.merged([SyntheticCollection(by_sensor[s]) for s in final.SENSORS[2025]])
    assert merged.scenes == [(1, 'LC09'), (2, 'LC08'), (4, 'LC08')]
    assert Counter(sensor for _, sensor in merged.scenes) == {'LC08': 2, 'LC09': 1}


def test_final_contract_and_metadata():
    grid, geometry = final.production_contract()
    assert (grid['width'], grid['height']) == (1100, 1120)
    assert grid['transform'] == [30, 0, 776640, 0, -30, 1433340]
    assert grid['transform'] != grid['pilot_grid']['transform']
    eligible = final.eligible_pixels(grid, geometry)
    assert 0 < eligible.sum() < eligible.size
    for year in final.SENSORS:
        assert final.season(year, grid) == [f'{year}-01-01', f'{year}-04-01']
    with pytest.raises(ValueError, match='EMPTY_COLLECTION'):
        pilot.assert_nonempty(0)
    run = dict(year=2005, version='v1', grid_id=grid['grid_id'],
               aoi_version=grid['aoi_version'], dates=final.season(2005, grid),
               scene_count=2, sensors={'LANDSAT_5': 2}, producing_commit='fixture')
    stack, qa = [final.export_metadata(run, p) for p in final.SCHEMA]
    assert stack['scope'] == qa['scope'] == 'final'
    assert stack['grid_id'] == qa['grid_id'] == grid['grid_id']
    assert stack['band_order_json'] != qa['band_order_json']


def test_full_tiff_masks_preserve_in_aoi_zero_and_thermal_gap(tmp_path):
    import numpy as np
    import rasterio

    grid = dict(crs='EPSG:32643', transform=[30, 0, 776640, 0, -30, 1433340],
                width=3, height=1)
    eligible = np.array([[True, True, False]])
    stack = np.full((7, 1, 3), -9999, dtype='float32')
    stack[:6, 0, 0] = .075
    qa = np.zeros((2, 1, 3), dtype='uint16')
    qa[0, 0, 0] = 1
    final.write_tiff(tmp_path / 'qa.tif', qa, 'qa', grid, eligible)
    final.write_tiff(tmp_path / 'stack.tif', stack, 'stack', grid, eligible)
    with rasterio.open(tmp_path / 'qa.tif') as ds:
        assert ds.nodata is None
        assert ds.read(masked=True)[1, 0].tolist() == [0, 0, None]
    with rasterio.open(tmp_path / 'stack.tif') as ds:
        assert ds.nodata == -9999
        assert bool(ds.read_masks(1)[0, 0]) and not ds.read_masks(7).any()


def test_duplicate_export_detects_asset_uri_even_with_a_different_task_name():
    asset = 'projects/example/assets/final/v1/stack_2020'
    task = {'description': 'manually_submitted', 'destination_uris': [
        f'https://code.earthengine.google.com/?asset={asset}']}
    assert final.task_matches(task, [asset], ['expected_task_name'])
    assert not final.task_matches(task, [asset + '5'], ['expected_task_name'])
