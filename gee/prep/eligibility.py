"""Canonical eligibility and full-cell EE aggregation, owned by Dayal.

AOI eligibility is a binary predicate at the fixed 30 m pixel centre. Geometry
clipping/intersection is never a second eligibility test during cell reduction.
"""
from gee.prep import shared_contract as c


def full_cells(ee, grid):
    """Construct the complete lattice with integer offsets and stable global IDs."""
    def make_row(row):
        def make_cell(col):
            x = ee.Number(grid['transform'][2]).add(ee.Number(col).multiply(300))
            north = ee.Number(grid['transform'][5]).subtract(ee.Number(row).multiply(300))
            geom = ee.Geometry.Rectangle([x, north.subtract(300), x.add(300), north],
                                         proj=ee.Projection(grid['crs']), geodesic=False)
            cell = ee.String('r').cat(ee.Number(row).format('%03d')).cat('_c').cat(ee.Number(col).format('%03d'))
            return ee.Feature(geom, {'cell_id': cell, 'cell_row': row, 'cell_col': col})
        return ee.List.sequence(0, grid['width'] // 10 - 1).map(make_cell)
    return ee.FeatureCollection(ee.List.sequence(0, grid['height'] // 10 - 1).map(make_row).flatten())


def reduce_cells(ee, image, grid, cells=None):
    """Unweighted sum on FULL aligned squares; retain explicit zero denominators."""
    return image.reduceRegions(collection=full_cells(ee, grid) if cells is None else cells,
                               reducer=ee.Reducer.sum().unweighted(), crs=grid['crs'],
                               crsTransform=grid['transform'], tileScale=4)


def denominator_cells(ee, grid, geometry):
    return reduce_cells(ee, c.ee_eligible(ee, grid, geometry), grid)


def environmental_cells(ee, env, grid, geometry):
    """Proposed consumer adapter: same support for numerator and denominator.

    Returned geometry is the original full cell. Empty cells have zero counts.
    Per-band means keep individual source validity; joint means are separately
    named. This is a producer-owned helper, not a change to Navya/Pulkit code.
    """
    eligible = c.ee_eligible(ee, grid, geometry)
    joint = env.mask().reduce(ee.Reducer.min()).gt(0).And(eligible)
    independent = env.updateMask(eligible)
    joint_env = env.updateMask(joint).regexpRename('^(.*)$', 'joint_$1')
    joint_count = joint.rename('joint_n').unmask(0, False)
    packed = independent.addBands(joint_env).addBands(eligible).addBands(joint_count)
    reducer = ee.Reducer.mean().combine(ee.Reducer.sum(), sharedInputs=True).unweighted()
    return packed.reduceRegions(collection=full_cells(ee, grid), reducer=reducer,
                                crs=grid['crs'], crsTransform=grid['transform'], tileScale=4)
