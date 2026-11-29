"""Real regression evidence; explicitly marked synthetic mutations test the guard."""
import csv
import json

import numpy as np
import pytest
from pyproj import Transformer

from gee.prep import denominator_investigation as d, eligibility, shared_contract as c

OUTPUT = d.DEFAULT_OUTPUT


def case(name):
    return json.loads((OUTPUT / 'cases' / f'{name}.json').read_text())


def test_real_46_cell_discrepancy_cannot_pass_corrected_denominator_guard():
    grid, geometry = c.load()
    corrected = d.validate_corrected(case('binary_full')['values'], grid, geometry)
    with pytest.raises(ValueError, match='exact canonical per-cell'):
        d.validate_corrected(case('legacy')['values'], grid, geometry)
    assert sum(corrected.values()) == 1202707 and len(corrected) == 12320
    # Synthetic mutation: a compensating +1/-1 cannot hide behind the right total.
    perturbed = dict(corrected)
    perturbed['r000_c021'] += 1
    perturbed['r000_c022'] -= 1
    assert sum(perturbed.values()) == 1202707
    with pytest.raises(ValueError, match='exact canonical per-cell'):
        d.validate_corrected(perturbed, grid, geometry)


def test_real_cause_decomposition_and_one_factor_controls():
    legacy, direct, corrected = [case(name)['values'] for name in ('legacy', 'default_point_predicate', 'binary_full')]
    geodesic = {k: direct[k]-corrected[k] for k in corrected if direct[k] != corrected[k]}
    rasterization = {k: legacy[k]-direct[k] for k in corrected if legacy[k] != direct[k]}
    assert (len(geodesic), sum(geodesic.values()), sum(map(abs, geodesic.values()))) == (40, 4, 224)
    assert (len(rasterization), sum(rasterization.values()), sum(map(abs, rasterization.values()))) == (8, 0, 8)
    assert len([k for k in legacy if legacy[k] != corrected[k]]) == 46
    assert sum(abs(legacy[k]-corrected[k]) for k in legacy) == 230
    assert case('legacy_constant')['values'] == legacy  # Clip masks do not produce the legacy pattern.
    assert case('legacy_sum')['values'] == legacy  # Mean/sum combination is not the cause.
    assert case('legacy_tol_001')['values'] == legacy  # Tightening default intersection error alone fails.
    assert case('legacy_planar')['differing_from_canonical'] == 21
    assert case('planar_tol_001')['differing_from_canonical'] == 7
    assert case('legacy_scale')['values'] != legacy  # Vector reduction changes under nominal projection specification.
    assert case('binary_scale')['values'] == corrected  # No change to exact centre membership.
    assert case('constant_full_scale')['values'] == case('constant_full')['values']
    specs = d.specifications()
    for name, spec in specs.items():
        if spec['parent']:
            parent = specs[spec['parent']]['parameters']
            changes = [k for k, v in spec['parameters'].items() if v != parent[k]]
            assert changes == [spec['changed_factor']], name


def test_real_exact_points_discriminate_geodesics_from_rasterization():
    with (OUTPUT / 'point_membership.csv').open() as f:
        points = list(csv.DictReader(f))
    with (OUTPUT / 'intersection_point_membership.csv').open() as f:
        intersected = {(int(r['row']), int(r['col'])): r for r in csv.DictReader(f)}
    assert len(points) == len(intersected) == 4600
    for row in points:
        point = intersected[int(row['row']), int(row['col'])]
        assert (row['planar_contains'] == 'True') == (row['canonical'] == '1')
        assert row['default_contains'] == point['default_intersection_contains']
    root = json.loads((OUTPUT / 'root_cause.json').read_text())
    assert root['status'] == 'demonstrated' and root['is_fixture'] is False


def test_real_inclusive_vs_strict_boundary_and_axis_order():
    grid, geometry = c.load()
    cols, rows = np.meshgrid(np.arange(grid['width'])+.5, np.arange(grid['height'])+.5)
    lon, lat = Transformer.from_crs(grid['crs'], 4326, always_xy=True).transform(
        grid['transform'][2]+30*cols, grid['transform'][5]-30*rows)
    w, s, e, n = c.bounds(geometry)
    strict = (lon>w) & (lon<e) & (lat>s) & (lat<n)
    assert np.array_equal(strict, c.eligible_pixels(grid, geometry))
    assert not np.any((lon==w) | (lon==e) | (lat==s) | (lat==n))


def test_corrected_ee_graph_has_no_second_vector_aoi_test():
    import ee
    from ee import apitestcase
    test = apitestcase.ApiTestCase()
    test.setUp()
    try:
        grid, geometry = c.load()
        denominator = eligibility.denominator_cells(ee, grid, geometry)
        env = ee.Image.constant([300, .2, .1, .3]).rename(['lst_c', 'ndvi', 'ndbi', 'ndwi'])
        stats = eligibility.environmental_cells(ee, env, grid, geometry)
        for graph in (denominator.serialize(), stats.serialize()):
            assert 'Image.pixelLonLat' in graph and 'Image.reduceRegions' in graph
            assert 'Geometry.intersection' not in graph and 'Image.clip' not in graph
            assert '776640' in graph and '1433340' in graph
    finally:
        test.tearDown()
