"""Synthetic fixtures and mocked API graphs; never independent scientific validation."""
import json
from pathlib import Path

import numpy as np
import pytest

from gee.prep import release, shared_contract as c
from tests.prep.fake_ee import EE, Image


def observation(sensor, qa=128, sat=0, temp=45000, optical=10000):
    grid, _ = c.load()
    adapter = grid['source_contract']['sensors'][sensor]
    return Image({**{b: optical for b in adapter['optical_bands']},
                  adapter['thermal_band']: temp, 'QA_PIXEL': qa, 'QA_RADSAT': sat})


@pytest.mark.parametrize('sensor', ['LT05', 'LC08', 'LC09'])
def test_sensor_masks_scaling_and_independence(sensor):
    grid, _ = c.load()
    adapter = grid['source_contract']['sensors'][sensor]
    def prepared(**kwargs):
        return c.prepare(EE, observation(sensor, **kwargs), sensor, grid)
    scaled = prepared()
    assert list(scaled.v) == c.BANDS
    assert list(scaled.v.values()) == pytest.approx([.075] * 6 + [302.8109])
    for bit in range(6):
        result = prepared(qa=1 << bit)
        assert all(result.m.values()) == (sensor == 'LT05' and bit == 2)
    for bit in adapter['optical_saturation_bits']:
        result = prepared(sat=1 << bit)
        assert not any(result.m[b] for b in c.OPTICAL)
        assert result.m['lst_k']
    for bit in adapter['thermal_saturation_bits']:
        result = prepared(sat=1 << bit)
        assert all(result.m[b] for b in c.OPTICAL)
        assert not result.m['lst_k']
    for bit in adapter['shared_radsat_excluded_bits']:
        assert not any(prepared(sat=1 << bit).m.values())
    for bit in ([7] if sensor == 'LT05' else [0, 7, 8, 9, 10]):
        assert all(prepared(sat=1 << bit).m.values())
    assert all(prepared(temp=0).m[b] for b in c.OPTICAL)
    assert not prepared(temp=0).m['lst_k']
    assert not any(prepared(optical=0).m[b] for b in c.OPTICAL)
    assert prepared(optical=0).m['lst_k']
    negative = prepared(optical=1000)
    assert negative.m['blue'] and negative.v['blue'] == pytest.approx(-.1725)
    raw = observation(sensor)
    raw.m[adapter['thermal_band']] = False
    assert not c.prepare(EE, raw, sensor, grid).m['lst_k']


def test_fixed_contract_and_source_windows():
    grid, geometry = c.load()
    assert grid['transform'] == [30, 0, 776640, 0, -30, 1433340]
    assert c.bounds(geometry) == (77.55, 12.65, 77.85, 12.95)
    assert c.eligible_pixels(grid, geometry).sum() == 1202707
    for year, expected in [(2005, ['LT05']), (2010, ['LT05']), (2015, ['LC08']),
                           (2020, ['LC08']), (2025, ['LC08', 'LC09'])]:
        assert c.dates(year, grid) == [f'{year}-01-01', f'{year}-05-01']
        assert c.sensors(year, 'primary', grid) == expected
    assert c.sensors(2025, 'l8_only', grid) == ['LC08']
    assert c.sensors(2025, 'l9_only', grid) == ['LC09']
    with pytest.raises(ValueError):
        c.sensors(2020, 'l9_only', grid)


def test_partial_cells_and_joint_coverage_thresholds():
    eligible = np.zeros((10, 30), dtype=bool)
    eligible[:, :10] = True
    eligible[:4, 10:20] = True
    first = eligible.copy()
    second = eligible.copy()
    first[0, :10] = False
    second[1:4, :10] = False
    second[0, 10:20] = False
    primary = c.coverage(eligible, first, second)
    assert primary['eligible'].tolist() == [[100, 40, 0]]
    assert primary['valid'].tolist() == [[60, 30, 0]]
    assert primary['fraction'][0, :2] == pytest.approx([.6, .75])
    assert np.isnan(primary['fraction'][0, 2])
    assert primary['included'].tolist() == [[False, False, False]]
    assert c.coverage(eligible, first, second, threshold=.5)['included'].tolist() == [[True, True, False]]
    assert not c.coverage(eligible, first, second, threshold=.9)['included'].any()


def test_annual_and_common_class_fractions_keep_class_validity_separate():
    eligible = np.ones((10, 10), dtype=bool)
    classes = np.ones((10, 10), dtype='uint8')
    classes[5:] = 4
    valid = np.ones_like(eligible)
    valid[:2] = False
    annual = c.class_fractions(classes, valid, eligible)
    assert annual[1][0, 0] == .375
    assert annual[4][0, 0] == .625
    other = np.ones_like(valid)
    other[-2:] = False
    common = c.coverage(eligible, valid, other)['common_valid']
    matched = c.class_fractions(classes, valid, eligible, common)
    assert matched[1][0, 0] == matched[4][0, 0] == .5
    with pytest.raises(ValueError, match='subset'):
        c.class_fractions(classes, valid, eligible, eligible)
    classes[5, 0] = 0
    with pytest.raises(ValueError, match='class codes'):
        c.class_fractions(classes, valid, eligible)


def test_geotiff_roundtrip_without_rasterio(tmp_path):
    grid = dict(width=3, height=2, transform=[30, 0, 776640, 0, -30, 1433340])
    for product, (names, _, dtype, _) in release.PRODUCTS.items():
        data = np.zeros((len(names), 2, 3), dtype=dtype)
        if product == 'stack':
            data[6] = -9999
        else:
            data[2] = 1
        path = tmp_path / f'{product}.tif'
        release.write_tiff(path, data, product, grid)
        assert release.reopen_tiff(path, data, product, grid)['dtype'] == dtype
        with pytest.raises(FileExistsError):
            release.write_tiff(path, data, product, grid)


def test_actual_api_graph_with_mocked_transport():
    import ee
    from ee import apitestcase
    case = apitestcase.ApiTestCase()
    case.setUp()
    try:
        grid, geometry = c.load()
        aoi = ee.Geometry(geometry, None, False)
        mask = c.ee_eligible(ee, grid, geometry)
        for sensor in ('LT05', 'LC08', 'LC09'):
            raw = c.collection(ee, sensor, aoi, ['2025-01-01', '2025-05-01'], grid)
            prepared = raw.map(lambda image: c.prepare(ee, image, sensor, grid))
            images = c.composite(ee, prepared, mask)
            for product, image in images.items():
                graph = image.serialize()
                assert f'LANDSAT/{sensor}/C02/T1_L2' in graph
                assert '2025-05-01' in graph and 'L2SP' in graph
                assert ('reduce.median' if product == 'stack' else 'reduce.count') in graph
                ee.batch.Export.image.toAsset(image=image, description='fixture_graph',
                    assetId='projects/fixture/assets/example', region=release.region(ee, grid),
                    crs=grid['crs'], crsTransform=grid['transform'], maxPixels=10_000_000)
    finally:
        case.tearDown()


def test_array_verification_rejects_wrong_masks_and_keeps_thermal_gap():
    eligible = np.array([[True, True, False]])
    stack = np.full((7, 1, 3), -9999., dtype='float32')
    stack[:6, 0, :2] = .075
    stack[6, 0, 0] = 302.8
    qa = np.array([[[2, 1, -1]], [[1, 0, -1]], [[1, 1, -1]]])
    valid = release.validate_arrays(stack, qa, eligible, 2)
    assert valid[:6, 0, 1].all() and not valid[6, 0, 1]
    qa[1, 0, 1] = 1
    with pytest.raises(ValueError, match='validity'):
        release.validate_arrays(stack, qa, eligible, 2)


def test_partial_release_inventory_is_not_ready(tmp_path):
    grid, _ = c.load()
    release.save(tmp_path / 'contract.json', grid)
    run = tmp_path / 'primary/2005/run.json'
    release.save(run, {'tasks': {'stack': 'fixture-task'}})
    with pytest.raises(RuntimeError, match='Incomplete release'):
        release.status(None, tmp_path)


def test_current_release_source_has_no_rasterio_import():
    import ast
    for module in (c, release):
        tree = ast.parse(Path(module.__file__).read_text())
        imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        imports += [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
        assert not any(name and name.startswith('rasterio') for name in imports)
