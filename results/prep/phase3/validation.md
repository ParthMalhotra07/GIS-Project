# Phase 3 full-study validation

## Spatial and seasonal prerequisites

The 2015 and 2020 v2 pilot pairs had real asset and TIFF reopen records
from Phase 2. Phase 3 reopened all four asset metadata records and all four
local TIFFs. The TIFF checksums match the Phase 2 record. The 400 × 500 pilots
are an integer window starting at column 300 and row 100 in the full grid.

Full-study v1 has CRS EPSG:32643, Earth Engine affine
`[30,0,776640,0,-30,1433340]`, dimensions 1100 × 1120, and bounds
`[776640,1399740,809640,1433340]` (west, south, east, north, metres).
The grid ID is `DAYAL_32643_30M_BBOX_V1` and AOI is `dayal-bbox-v1`.
The independent Earth Engine and local inverse-projection eligibility
calculations agreed on 1,202,707 centers. There are 29,293 centers outside the
AOI within the rectangular grid. The same Jan 1 inclusive to Apr 1 exclusive
window applies to each year. The original plan and existing Phase 2 decision
record support this selection.

## Real data validation method

The versioned task, source scene and run records are under `v1/YYYY/`.
The asset metadata checks cover every band's CRS, affine, dimensions and
pixel type, and the image properties for version, scope, producing commit,
AOI, scene count, sources, season and ordered band names and units.

Exact-grid GeoTIFFs were assembled from stripes of the reopened assets for the
Earth Engine request size limit. Each stripe's CRS, affine and dimensions were
checked before assembly. Final TIFF verification rereads the complete grids,
compares all data with the downloaded arrays and checks masks, units, data
types and nodata. An internal QA TIFF mask distinguishes pixels outside the
AOI from valid zero observation counts. Earth Engine QA mask eligibility is
checked pixel by pixel against an independent local inverse projection. Every
stack band is checked against the corresponding optical or thermal QA count.
Separate Earth Engine reductions detect valid -9999 sentinels and compare
binary stack masks against QA over the full extent.

Candidate samples AC002 (roof/industrial), AC007 (mixed vegetation/industrial)
and AC023 (lake) are based on repository coordinates and can include mixed
30 m pixels. Per-year validation records include all seven stack values and
both QA counts. Synthetic adapter, merge, season, scale, grid and mask tests
are separate under `tests/prep/`. The full Python suite passed 76 tests.
The existing Code Editor pilot checks and syntax checks passed.

## Producer and consumer status

The producing commit is `a48154617422ed3832383608d9cc4c753b3574e9`.
The later evidence commit records the results of reopening those exports.
Phase 3 cloud checks used Dayal's authorized local Earth Engine OAuth. Final
asset access and acceptance still need separate teammate checks. Navya's
workstream contains later pilot source checks, but the records do not identify
the credential context or establish final asset access.

All five Parth aligned_v4 Earth Engine class maps were reopened read-only.
Every band shares the same affine, CRS and dimensions as the full grid. This
checks spatial compatibility. Parth's original code uses a different seasonal
end date, so class-map source dates require separate provenance confirmation.
Navya's existing five-year thermal builder independently uses January–April
(May 1 exclusive) and Landsat 9 only in 2025. Those products have different
inputs. Any rerun against Dayal's ready final manifest belongs to Navya.
Pulkit still needs to confirm common cell numbering and the coverage
denominator. No teammate-owned assets or report sections were edited.

The real raw-sensor probes independently checked all six mapped optical DNs and
one thermal DN at roof and lake candidate points for Landsat 5, 8 and 9.
The lake candidate carried QA water bit 7 in all three selected acquisitions and
retained optical and thermal measurements. The product IDs, DNs, QA values
and scaled observations are in `raw_sensor_probes.json`.

The 2015 and 2020 final TIFFs were compared directly with the Phase 2 pilot
TIFFs at window (column 300, row 100, width 400, height 500). Both products in
each year matched in every value, binary mask and window affine.

The Landsat 5 SWIR1 tails in 2005 and 2010 reached 1.6022125. At the
probed maximum in each year, an accepted source sample had SR_B5=65535
and QA_RADSAT=0. The [USGS Level-2 science product table](https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products)
lists 65455 as the upper valid reflectance DN. These are flagged observations
from the source product that passed the recorded QA mask. A different
range-based mask would change the product contract and would require a
separately versioned release. The observed DNs and flags are in
`landsat5_swir1_tail.json`.

## Full-study results

All ten export tasks completed on attempt 1. All ten Earth Engine assets and
matching local TIFFs reopened and passed the checks above. The eligible
denominator is 1,202,707 per year and group. Task IDs, file checksums and full
reopen evidence are in each year directory.

| Year | Scenes | Joint optical valid | Thermal valid | Coverage in each group | LST range (K) |
|---|---:|---:|---:|---:|---:|
| 2005 | 8 | 1,202,669 | 1,202,669 | 99.99684% | 296.68–322.07 |
| 2010 | 7 | 1,202,673 | 1,202,673 | 99.99717% | 293.89–322.81 |
| 2015 | 4 | 1,202,704 | 1,202,704 | 99.99975% | 293.81–320.38 |
| 2020 | 6 | 1,202,707 | 1,202,707 | 100.00000% | 294.09–321.85 |
| 2025 | 18 | 1,202,699 | 1,202,699 | 99.99933% | 288.00–320.24 |

The two support groups were calculated independently. Their binary masks
coincide within each seasonal median. Per-pixel observation counts still
differ in 2015, 2020 and 2025. In-AOI zero counts are 38, 34, 3, 0 and 8 by
year. These locations lack clear valid observations under the input and QA
rules. The records do not attribute each gap to a specific cause. This release
has no optical-supported pixel with missing composite thermal data. The
synthetic tests cover that case, and the real QA counts remain independent.

The comparable histogram bins and the min, p02, median, p98 and max for each
band are in the year-specific validation records. The Landsat 5 blue medians
are 0.0674 and 0.0625, compared with 0.0526 and 0.0511 for the Landsat 8
pair and 0.0445 for 2025. NIR exceeds the median red reflectance in every year.
The 2025 composite has lower medians in all six optical bands than 2020.
Scene dates, sensor responses and landscape conditions differ across years,
so the shifts alone do not establish a causal explanation. Optical extremes
and negative values are recorded by year and band in `comparison.json`.
No empirical cross-sensor adjustment, reflectance clipping or thermal
interpolation was applied.

The roof candidate ranges from 309.29 to 317.20 K, the mixed vegetation
candidate from 305.42 to 310.59 K, and the lake candidate from 298.66 to
299.90 K across the five medians. Full sample values and counts are recorded
for each year. Low-count support remains visible: 40,490 optical pixels in
2005 and 101 in 2025 have only one valid observation. Use the QA histograms
to review support in every year.
