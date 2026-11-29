"""Real EE membership controls for all 4,600 pixels in the 46 discrepant cells.

Run as python -m gee.prep.denominator_points. No authentication or I/O on import.
"""
import json
import argparse
from pathlib import Path

from pyproj import Transformer

from gee.prep import shared_contract as c
from gee.prep.denominator_investigation import DEFAULT_OUTPUT
from gee.prep.navya_reconciliation import counts
from gee.prep.release import save, table


def check_points(ee, output=DEFAULT_OUTPUT):
    root = c.ROOT
    grid, geometry = c.load()
    old = counts(root / 'results/thermal/cell_stats_2005.csv', 'eligible_pixels', full_lattice=True)
    canonical = counts(output.parent / 'cell_eligibility.csv', 'eligible_pixel_count')
    default = ee.FeatureCollection(json.loads((root / 'config/aoi.geojson').read_text())).geometry()
    planar = ee.Geometry(geometry, None, False)
    transformer = Transformer.from_crs(grid['crs'], 4326, always_xy=True)
    west, south, east, north = c.bounds(geometry)
    features = []
    for cell in sorted(k for k in old if old[k] != canonical.get(k, 0)):
        cell_row, cell_col = map(int, cell[1:].split('_c'))
        for row in range(cell_row*10, cell_row*10+10):
            for col in range(cell_col*10, cell_col*10+10):
                x, y = grid['transform'][2]+30*(col+.5), grid['transform'][5]-30*(row+.5)
                lon, lat = transformer.transform(x, y)
                features.append(ee.Feature(ee.Geometry.Point([lon, lat]), dict(
                    cell_id=cell, row=row, col=col, x=x, y=y, lon=lon, lat=lat,
                    canonical=int(west <= lon <= east and south <= lat <= north))))
    original_points = ee.FeatureCollection(features)
    labelled = original_points.map(lambda f: f.set(
        'default_contains', default.contains(f.geometry(), .001)).set(
        'planar_contains', planar.contains(f.geometry(), .001)))
    props = ['cell_id', 'row', 'col', 'x', 'y', 'lon', 'lat', 'canonical', 'default_contains', 'planar_contains']
    values = labelled.reduceColumns(ee.Reducer.toList(len(props)), props).getInfo()['list']
    records = [dict(zip(props, row)) for row in values]
    if len(records) != 4600:
        raise ValueError('Real discrepant-point control must contain exactly 4,600 pixels')
    table(output / 'point_membership.csv', records)
    summary = {}
    for name in ['canonical', 'default_contains', 'planar_contains']:
        totals = {cell: sum(bool(row[name]) for row in records if row['cell_id'] == cell)
                  for cell in {row['cell_id'] for row in records}}
        summary[name] = dict(sum_in_differing_cells=sum(totals.values()),
            different_from_canonical=sum(n != canonical.get(k, 0) for k, n in totals.items()),
            different_from_navya=sum(n != old[k] for k, n in totals.items()), cell_counts=totals)
    save(output / 'point_membership_summary.json', summary)

    def intersected_membership(feature):
        row = ee.Number(feature.get('row')).divide(10).floor()
        col = ee.Number(feature.get('col')).divide(10).floor()
        x = ee.Number(grid['transform'][2]).add(col.multiply(300))
        north = ee.Number(grid['transform'][5]).subtract(row.multiply(300))
        cell = ee.Geometry.Rectangle([x, north.subtract(300), x.add(300), north],
                                     proj=ee.Projection(grid['crs']), geodesic=False)
        return feature.set('default_intersection_contains', cell.intersection(default, 1).contains(
            feature.geometry(), .001)).set('planar_intersection_contains', cell.intersection(planar, 1).contains(
            feature.geometry(), .001))
    props = ['cell_id', 'row', 'col', 'canonical', 'default_intersection_contains', 'planar_intersection_contains']
    values = original_points.map(intersected_membership).reduceColumns(
        ee.Reducer.toList(len(props)), props).getInfo()['list']
    records = [dict(zip(props, row)) for row in values]
    table(output / 'intersection_point_membership.csv', records)
    summary = {name: {cell: sum(bool(row[name]) for row in records if row['cell_id'] == cell)
                     for cell in {row['cell_id'] for row in records}} for name in props[-2:]}
    save(output / 'intersection_point_membership_summary.json', summary)
    print('Checked direct and intersected EE membership at all 4,600 discrepant-cell centres.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    import ee
    config = json.loads((c.ROOT / 'config/earthengine.json').read_text())
    ee.Initialize(project=config['project'])
    check_points(ee, args.output)


if __name__ == '__main__':
    main()
