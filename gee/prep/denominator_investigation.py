"""Controlled real EE denominator investigation. Never modifies consumer code or data."""
import argparse
import csv
import json
import math
import subprocess
from pathlib import Path

from gee.prep import eligibility, shared_contract as c
from gee.prep.navya_reconciliation import counts
from gee.prep.release import save, table

DEFAULT_OUTPUT = c.ROOT / 'results/prep/shared_contract_v2/reconciliation_v2'


def specifications():
    base = dict(geometry='default', mask='clip', intersection=True, tolerance_m=1,
                intersection_crs=None, weighted=False, scale_only=False, reducer='combined')
    changes = [
        ('legacy', None, {}),
        ('legacy_planar', 'legacy', {'geometry': 'planar'}),
        ('legacy_tol_001', 'legacy', {'tolerance_m': .001}),
        ('planar_tol_001', 'legacy_planar', {'tolerance_m': .001}),
        ('legacy_utm', 'legacy', {'intersection_crs': 'EPSG:32643'}),
        ('planar_utm', 'legacy_planar', {'intersection_crs': 'EPSG:32643'}),
        ('legacy_wgs84', 'legacy', {'intersection_crs': 'EPSG:4326'}),
        ('planar_wgs84', 'legacy_planar', {'intersection_crs': 'EPSG:4326'}),
        ('legacy_constant', 'legacy', {'mask': 'constant'}),
        ('planar_constant', 'legacy_planar', {'mask': 'constant'}),
        ('legacy_binary', 'legacy', {'mask': 'binary'}),
        ('planar_binary', 'legacy_planar', {'mask': 'binary'}),
        ('legacy_full', 'legacy', {'intersection': False}),
        ('planar_full', 'legacy_planar', {'intersection': False}),
        ('binary_full', 'legacy_binary', {'intersection': False}),
        ('legacy_weighted', 'legacy', {'weighted': True}),
        ('legacy_scale', 'legacy', {'scale_only': True}),
        ('legacy_sum', 'legacy', {'reducer': 'sum'}),
        ('constant_full', 'legacy_constant', {'intersection': False}),
        ('default_point_predicate', 'binary_full', {'geometry': 'default_geodesic_predicate'}),
        ('constant_full_scale', 'constant_full', {'scale_only': True}),
        ('binary_scale', 'binary_full', {'scale_only': True}),
    ]
    result = {}
    for name, parent, delta in changes:
        result[name] = dict(parent=parent, changed_factor=next(iter(delta), 'baseline'),
                            parameters={**(result[parent]['parameters'] if parent else base), **delta})
    return result


def geodesic_predicate(ee, grid, geometry):
    """Exact great-circle edge equation, independent of vector rasterization."""
    west, south, east, north = c.bounds(geometry)
    coords = ee.Image.pixelLonLat().reproject(grid['crs'], grid['transform'])
    longitude = coords.select('longitude')
    latitude = coords.select('latitude')
    radians = longitude.multiply(math.pi / 180)
    def edge(phi):
        def xyz(lon):
            p, l = math.radians(phi), math.radians(lon)
            return (math.cos(p)*math.cos(l), math.cos(p)*math.sin(l), math.sin(p))
        a, b = xyz(west), xyz(east)
        normal = (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
        return radians.cos().multiply(normal[0]).add(radians.sin().multiply(normal[1])).multiply(
            -1 / normal[2]).atan().multiply(180 / math.pi)
    return longitude.gte(west).And(longitude.lte(east)).And(latitude.gte(edge(south))).And(
        latitude.lte(edge(north))).rename('eligible')


def run_case(ee, name, spec, grid, geometry, output):
    """One full-lattice case, saved with the actual serialized graph and raw counts."""
    p = spec['parameters']
    aoi = (ee.FeatureCollection(json.loads((c.ROOT / 'config/aoi.geojson').read_text())).geometry()
           if p['geometry'] == 'default' else ee.Geometry(geometry, None, False))
    image = ee.Image.constant(1).rename('eligible').reproject(ee.Projection(grid['crs'], grid['transform']))
    if p['mask'] == 'clip':
        image = image.clip(aoi).unmask(0, False)
    elif p['mask'] == 'binary':
        image = (geodesic_predicate(ee, grid, geometry) if p['geometry'] == 'default_geodesic_predicate'
                 else c.ee_eligible(ee, grid, geometry))
    image = image.addBands(image.rename('diagnostic_duplicate'))
    cells = eligibility.full_cells(ee, grid)
    if p['intersection']:
        if p['intersection_crs']:
            cells = cells.map(lambda f: f.setGeometry(f.geometry().intersection(
                aoi, p['tolerance_m'], ee.Projection(p['intersection_crs']))))
        else:
            cells = cells.map(lambda f: f.setGeometry(f.geometry().intersection(aoi, p['tolerance_m'])))
    reducer = (ee.Reducer.mean().combine(ee.Reducer.sum(), sharedInputs=True)
               if p['reducer'] == 'combined' else ee.Reducer.sum())
    if not p['weighted']:
        reducer = reducer.unweighted()
    kwargs = dict(collection=cells, reducer=reducer, crs=grid['crs'], tileScale=4)
    kwargs.update(dict(scale=30) if p['scale_only'] else dict(crsTransform=grid['transform']))
    reduced = image.reduceRegions(**kwargs)
    prop = 'eligible_sum' if p['reducer'] == 'combined' else 'eligible'
    control = ee.Feature(reduced.filter(ee.Filter.eq('cell_id', 'r050_c050')).first()).toDictionary().getInfo()
    if control.get(prop) != 100:
        raise ValueError(f'{name}: output schema/interior count failed: {control}')
    pairs = reduced.reduceColumns(ee.Reducer.toList(2), ['cell_id', prop]).getInfo()['list']
    raw = {cell: value for cell, value in pairs}
    domain = [f'r{r:03d}_c{col:03d}' for r in range(112) for col in range(110)]
    values = {cell: raw.get(cell, 0) for cell in domain}
    if len(raw) != len(pairs) or not set(raw).issubset(domain):
        raise ValueError('Duplicate/unknown case output IDs')
    canonical = counts(output.parent / 'cell_eligibility.csv', 'eligible_pixel_count')
    observed = counts(c.ROOT / 'results/thermal/cell_stats_2005.csv', 'eligible_pixels', full_lattice=True)
    record = dict(case=name, **spec, total=sum(values.values()),
                  differing_from_canonical=sum(abs(n-canonical.get(k, 0)) > 1e-8 for k, n in values.items()),
                  differing_from_navya=sum(abs(n-observed[k]) > 1e-8 for k, n in values.items()),
                  absolute_difference_from_canonical=sum(abs(n-canonical.get(k, 0)) for k, n in values.items()),
                  max_fractional_count=max(abs(n-round(n)) for n in values.values()),
                  output_property=prop, evaluated_cells=len(values), null_empty_outputs=12320-len(raw), values=values)
    save(output / 'cases' / f'{name}.json', record)
    save(output / 'graphs' / f'{name}.json', json.loads(reduced.serialize()))
    print({k: v for k, v in record.items() if k not in ('parameters', 'values')}, flush=True)
    return record


def validate_corrected(values, grid, geometry):
    """Reject a wrong total OR a compensating per-cell error on real inputs."""
    import numpy as np
    expected = c.cell_counts(c.eligible_pixels(grid, geometry))
    domain = {f'r{r:03d}_c{col:03d}': int(expected[r, col])
              for r in range(expected.shape[0]) for col in range(expected.shape[1])}
    if set(values) != set(domain) or any(values[cell] != count for cell, count in domain.items()):
        raise ValueError('Corrected denominator differs from exact canonical per-cell membership')
    if sum(values.values()) != 1202707:
        raise ValueError('Corrected total differs from the fixed accepted AOI')
    return domain


def summarize(output):
    grid, geometry = c.load()
    cases = {name: json.loads((output / 'cases' / f'{name}.json').read_text()) for name in specifications()}
    canonical = validate_corrected(cases['binary_full']['values'], grid, geometry)
    legacy, direct = [cases[name]['values'] for name in ('legacy', 'default_point_predicate')]
    historical = {year: counts(c.ROOT / f'results/thermal/cell_stats_{year}.csv', 'eligible_pixels', full_lattice=True)
                  for year in (2005, 2010, 2015, 2020, 2025)}
    if any(legacy != values for values in historical.values()):
        raise ValueError('Legacy case no longer reproduces all historical cell tables')
    points = list(csv.DictReader((output / 'point_membership.csv').open()))
    intersections = list(csv.DictReader((output / 'intersection_point_membership.csv').open()))
    original_points = {(int(r['row']), int(r['col'])): r for r in points}
    for row in intersections:
        original = original_points[(int(row['row']), int(row['col']))]
        if row['default_intersection_contains'] != original['default_contains']:
            raise ValueError('Default intersection changes direct point membership; revise attribution')
    for cell in {row['cell_id'] for row in points}:
        selected = [row for row in points if row['cell_id'] == cell]
        truth = lambda key: sum(str(row[key]).lower() in ('true', '1') for row in selected)
        if truth('planar_contains') != canonical[cell] or truth('default_contains') != direct[cell]:
            raise ValueError('Independent EE point membership does not validate the analytic predicates')
    rows, annual = [], []
    for cell in sorted(canonical):
        producer, consumer, geodesic = canonical[cell], legacy[cell], direct[cell]
        if producer == consumer:
            continue
        row, col = int(cell[1:4]), int(cell[-3:])
        item = dict(cell_id=cell, cell_row=row, cell_col=col, grid_id=grid['grid_id'],
                    crs=grid['crs'], source_row_start=row*10, source_row_stop=row*10+10,
                    source_col_start=col*10, source_col_stop=col*10+10,
                    west=grid['transform'][2]+col*300, north=grid['transform'][5]-row*300,
                    east=grid['transform'][2]+(col+1)*300, south=grid['transform'][5]-(row+1)*300,
                    producer_count=producer, consumer_count=consumer,
                    signed_difference=consumer-producer, absolute_difference=abs(consumer-producer),
                    geodesic_direct_count=geodesic, geodesic_difference=geodesic-producer,
                    vector_region_rasterization_difference=consumer-geodesic,
                    corrected_count=producer, corrected_difference=0)
        rows.append(item)
        annual.extend(dict(year=year, **item) for year in historical)
    if len(rows) != 46 or sum(r['absolute_difference'] for r in rows) != 230:
        raise ValueError('Expected real 46-cell diagnostic was not reproduced')
    table(output / 'cell_diagnostic.csv', rows)
    table(output / 'annual_cell_diagnostic.csv', annual)
    table(output / 'corrected_cell_eligibility.csv', [dict(cell_id=k, cell_row=int(k[1:4]), cell_col=int(k[-3:]),
          eligible_pixel_count=v, grid_id=grid['grid_id']) for k, v in sorted(canonical.items())])
    summaries = []
    for name, case in cases.items():
        parent = cases.get(case['parent'])
        actual_changed = [] if parent is None else [key for key, value in case['parameters'].items()
                                                   if value != parent['parameters'][key]]
        if parent and actual_changed != [case['changed_factor']]:
            raise ValueError('Experiment changed more than one configured factor')
        summaries.append({key: case[key] for key in ('case', 'parent', 'changed_factor', 'total',
            'differing_from_canonical', 'differing_from_navya', 'absolute_difference_from_canonical',
            'max_fractional_count', 'evaluated_cells')})
    table(output / 'experiment_summary.csv', summaries)
    table(output / 'before_after_by_year.csv', [dict(year=year, before=sum(values.values()),
          after=sum(canonical.values()), before_differing_cells=46, after_differing_cells=0,
          before_absolute_cell_difference=230, after_absolute_cell_difference=0,
          archived_table_rewritten=False) for year, values in historical.items()])
    save(output / 'root_cause.json', dict(status='demonstrated', is_fixture=False,
         producing_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=c.ROOT, text=True).strip(),
         input_sha256={name: c.sha256(c.ROOT / name) for name in ('config/grid.json', 'config/aoi.geojson')},
         canonical_total=sum(canonical.values()), historical_total=sum(legacy.values()),
         geodesic_direct_cells=sum(direct[k] != canonical[k] for k in canonical),
         geodesic_net=sum(direct[k]-canonical[k] for k in canonical),
         geodesic_absolute=sum(abs(direct[k]-canonical[k]) for k in canonical),
         vector_region_rasterization_cells=sum(legacy[k] != direct[k] for k in canonical),
         vector_region_rasterization_net=sum(legacy[k]-direct[k] for k in canonical),
         vector_region_rasterization_absolute=sum(abs(legacy[k]-direct[k]) for k in canonical),
         combined_differing_cells=len(rows), combined_absolute_difference=230,
         one_factor_experiments=len(cases), all_12320_corrected_cells_match=True,
         corrected_method='binary inverse-WGS84 30 m centre predicate; unweighted sums on full 300 m integer-offset cells',
         root_cause='Default geodesic AOI edge semantics plus vector-region intersection/reprojection/rasterization inclusion, replacing the accepted constant-latitude point predicate.',
         precision_limit='The measured eight-cell rasterization residual is attributed at the EE operation level; no undocumented backend rounding/quantization algorithm is claimed.',
         archived_tables_corrected=False, consumer_adoption='Latest merged Pulkit grid already matches canonical; archived Navya statistics require owner rerun.'))
    print('Demonstrated root cause; corrected total 1202707; all 12320 cell counts match.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--cases', nargs='+')
    parser.add_argument('--summarize', action='store_true')
    args = parser.parse_args()
    if args.summarize:
        summarize(args.output)
        return
    import ee
    config = json.loads((c.ROOT / 'config/earthengine.json').read_text())
    ee.Initialize(project=config['project'])
    grid, geometry = c.load()
    specs = specifications()
    for name in args.cases or specs:
        path = args.output / 'cases' / f'{name}.json'
        if path.exists():
            record = json.loads(path.read_text())
            if record['parameters'] != specs[name]['parameters']:
                raise ValueError('Saved experiment has different parameters; choose a new version')
            print('Preserved existing case', name, flush=True)
        else:
            run_case(ee, name, specs[name], grid, geometry, args.output)


if __name__ == '__main__':
    main()
