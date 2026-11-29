# Pulkit/Navya integration handoff

Prepared locally for review; no external message sent. Main inspected at
`16dd54977880d576654f112d8592a29b45c08882`, consumer branch at
`cd8f26b5ab851341c00fb3563a18d4cff6d6c7b3`.

Your merged `analysis/change/grid.py` and lattice already match the producer
pixel-for-pixel and cell-for-cell. Do not change their 1,202,707 denominator.
The historical `gee/thermal/stats.py::_real_cell_stats` path is different.
Its default geodesic AOI and vector-region rasterization account for all
46 differences, including the net +4 and absolute cell difference 230.
See the [root-cause report](README.md) and [46-cell diagnostic](cell_diagnostic.csv).

For the owner of that old statistics path, the precise proposed replacement is:

```python
from gee.prep.shared_contract import ee_eligible

# grid and geometry come from the agreed, unchanged current contract.
eligible = ee_eligible(ee, grid, geometry)
joint = env.mask().reduce(ee.Reducer.min()).gt(0).And(eligible)
joint_n = joint.rename('joint_n').unmask(0, sameFootprint=False)
image = env.updateMask(joint).addBands(eligible).addBands(joint_n)
reducer = ee.Reducer.mean().combine(ee.Reducer.sum(), sharedInputs=True).unweighted()
reduced = image.reduceRegions(
    collection=cells,  # FULL original aligned 300 m squares, including zero cells
    reducer=reducer, crs=grid['crs'], crsTransform=grid['transform'], tileScale=4)
# Keep the existing eligible_sum/joint_n_sum to output-column mapping.
# Do not clip eligible/joint_n and do not call cell.intersection(aoi, 1).
```

This preserves the old jointly valid environmental means while putting both
counts and measurements on canonical support. The producer-owned
`gee.prep.eligibility.environmental_cells` additionally exposes independent
per-band means and explicitly named joint means for future use; consumers
must choose their intended validity domain explicitly.

Use `corrected_cell_eligibility.csv` to assert all 12,320 IDs and counts,
not only the total. Rerun all five years into a new release, compare every
cell, and retain the old CSVs. Do not replace only the denominator column.
The five old tables and all private/source rasters are unchanged here.

The v2 stack/QA exports already implement canonical eligibility. Their image
producing commit remains `af31de4c27a9d521ec47ca04b4d5f7f16469209e`.
The canonical helper/investigation producing commit is `8c1e09a`; full hashes,
EE metadata, sampled discrepant cells and tests accompany this report.

Class-dependent reruns still require compatible Parth classifications and
harmonized environmental inputs. Independent reference accuracy and consumer
access under teammate accounts are not established by this denominator check.
