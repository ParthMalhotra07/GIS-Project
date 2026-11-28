# Grid handoff for Navya

Prepared by Dayal Gupta, taking over Pulkit Pandey's assigned Phase 1 on
2026-11-27. Prepared locally; **not sent externally**.

Load **`analysis/change/cells.gpkg`**, layer **`cells`**. Actual publisher URI:
`file:///Users/dayalgupta/Desktop/GIS-Project/analysis/change/cells.gpkg`.
Transfer/checkout-relative path is portable; consumer access is untested.

| Contract | Value |
|---|---|
| Grid ID | `DAYAL_32643_30M_BBOX_V1_300M_V1` |
| Source grid ID | `DAYAL_32643_30M_BBOX_V1` |
| AOI version | `dayal-bbox-v1` |
| CRS | EPSG:32643 |
| Source affine, EE order | `[30,0,776640,0,-30,1433340]` |
| Source dimensions | 1100 columns × 1120 rows |
| Cells delivered | 12,211 eligible squares |
| Eligible pixels | 1,202,707, exactly partitioned |
| Pixel-based eligible area | 1082.4363 km² |

IDs use existing `rNNN_cNNN`, zero-based global row/column from the northwest
origin, row southward and column eastward. Global source `(r,c)` belongs to
`r{r//10:03d}_c{c//10:03d}`. Start offsets inclusive, stops exclusive. Keep
canonical 300 m squares for Queen neighbours; do not replace them with clipped
AOI geometries. Join with `grid_id` and `cell_id`, never GeoPackage FID.

```python
import fiona
from analysis.change.grid import load_contract, pixel_to_cell
with fiona.open("analysis/change/cells.gpkg", layer="cells") as src:
    print(src.crs, len(src))
    by_id = {f["properties"]["cell_id"]: f for f in src}
grid, _, _ = load_contract()
print(pixel_to_cell(grid, 100, 300).item())  # r010_c030
```

The pilot adds row offset 100 and column offset 300 to local pixel indices.
It selects 2,000 unchanged global cells, `r010_c030` through `r059_c069`.

Coverage proposal for confirmation:

`valid_fraction = valid eligible pixels / eligible in-AOI pixel centres`.
Retain at **>= 0.5**. Exclude zero-eligible cells. Use LST's own mask/nodata for
thermal, the selected bands' shared valid intersection for joint analyses and
independent optical validity for optical work. Intersect with the canonical AOI
mask even if the producer asset exposes valid-looking values outside it.

Examples: interior 50/100 passes, 49/100 fails; boundary 20/40 passes and 19/40
fails. Real `r000_c022` has 4 eligible pixels: 2/4 passes, 1/4 fails. Full-square
area remains 0.09 km², eligible area is 0.0036 km².

Your current tables have 12,320 rows, including empty cells, and 1,202,711
eligible pixels. This grid drops 109 empty lattice cells and uses Dayal's
1,202,707-centre mask. There are 46 count mismatches **per year**, with the same
pattern across all five years. Reconcile the exact
[`difference table`](../../results/change/phase1/navya_denominator_differences.csv)
before reusing the old counts. The cause is not established here; no producer
tables were edited. For example, `r000_c021` is absent here (0 versus your 4),
and `r000_c022` has 4 versus your 10.

Actual validation: reopened EPSG:32643 GeoPackage; 12,211 unique IDs and valid
geometries; zero positive-area overlap; exact eligible partition; zero source
pixel vertex alignment error; real 2020 final and pilot TIFF metadata matched.
Full-study preview over real 2020 RGB was visually inspected. Machine evidence
is in [`validation_real.json`](../../results/change/phase1/validation_real.json),
with configuration hashes and exact validated dependency versions alongside it.

Pending: your independent file load/access and acceptance; Pulkit's confirmation
of the formula and boundary cases; team AOI/grid acceptance; the 46 boundary
differences; downstream Drive TIFF reopening. Your current environmental EE
assets were freshly reopened and match the grid, but use a different season and
2025 sensor selection from Dayal's accepted imagery release. Confirm which
source release to use before later joint temporal analysis.
