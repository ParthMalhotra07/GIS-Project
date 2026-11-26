# Phase 4 delivery audit and reproduction

The audit began from a clean main at
`cbaad0a96c7f292eb4c444095b3d9a48851d5159`. The shared guide and Dayal's plan
were consulted as references. Dayal's full-study contract, assets, manifest
rows and pilot history agree. The Phase 4 export uses a separate audit version
and stays outside the ready delivery manifest.

## Real full-study checks

[delivery_audit.csv](delivery_audit.csv) is the product inventory. All ten
`scope=final,version=v1,status=ready` entries in `manifests/dayal.csv`
resolved to both an Earth Engine asset and a readable TIFF. The audit checked
duplicate keys, ready placeholders, portable paths, units, season, source
inventories, completed task records and the producing commit in Git. Publisher
file URIs and portable relative paths resolve to the same product suffixes.
No manifest row required a correction.

Earth Engine metadata, a fresh sample for each year and complete-grid mask
reductions passed. The local rasters matched the exact full grid, expected band
order and types, unit tags, nodata, AOI mask and the Phase 3 SHA256 checksums.
All eligible QA counts were bounded by the scene inventory, and stack masks
equaled the corresponding positive QA counts. The coverage table reconciles
with full local arrays independently for joint optical and thermal support.
The full-study raster pairs happen to have the same binary optical and thermal
support within each year. Independent optical validity when thermal is absent
is checked in the synthetic tests. The source QA range flags and absence of
empirical cross-sensor harmonization remain documented in Phase 3 evidence.

Six published pilot assets were reopened. The four ready v2 pilot TIFFs
match their earlier checksums. Both rejected 2020 pilot v1 assets still have
401 columns and west origin 785610, which records why they are excluded.

## Consumer checks

Dayal's cloud account reopened the five Parth and five Navya rasters selected
through their manifests. Each band's CRS, affine, dimensions and derived bounds
match Dayal full-study v1. Their Drive TIFFs were unavailable in the local
workspace and were not reopened. The actual Dayal optical bands can be read
in the required order. Navya's Python derivation also ran over the five
actual Dayal TIFF arrays and produced Celsius from kelvin with one 273.15
subtraction and the expected thermal mask. Navya's published outputs retain
their separate January–April source provenance and their Landsat 9-only
selection in 2025. Parth's exact map-source dates remain a separate check.

No Pulkit cell geometry was available. Navya's five real tables each contain
12,320 uniquely indexed cells, with zero-based `rNNN_cNNN` IDs. Her fallback
grid arithmetic aligns a 112 × 110 array of 300 m cells to the full origin
and 10 × 10 source pixels. Observed retention agrees with joint valid count
divided by eligible count and a 50% threshold. This documents Navya's rule.
Pulkit's rule and geometry still need confirmation. Her tables total
1,202,711 eligible pixels versus Dayal's 1,202,707, with 46 cells differing
each year. `cell_interface.json` lists them for joint reconciliation.
The audit did not establish the cause of the discrepancy.

## Actual isolated pilot rebuild

A fresh local clone at detached commit
`cbaad0a96c7f292eb4c444095b3d9a48851d5159` used a separate Python 3.13
environment and the documented requirements. The initial task/output checks
found no matching audit version in use. The documented pilot preprocessing
selected the original six 2020 Landsat 8 L2SP scenes and submitted new stack
and QA tasks to `pilot/audit_phase4_2020/`. Stack task
`RUPZZYYAGMOA2YMKAFBMOF4U` and QA task `KXWD4KOLTTZXYW63VW55A4XS`
completed. Both new assets and TIFFs were reopened and validated.

The comparison with the original v2 TIFFs used absolute tolerance 1e-6 and
relative tolerance 1e-7 for stack values, and exact QA and binary masks.
Every stack value and QA count was identical in this run. Maximum absolute
difference was zero in both products. Grid, band metadata, all nine coverage
rows and 21 representative band values matched. Both years of ready pilot
history remain separate from this rebuild. File byte identity is not asserted.

The `pilot_reproduction/` directory retains the actual scene inventory, task
records, asset metadata, run version, checksums and isolated dependencies.
The current checkout passed 76 Python tests and the JavaScript pilot fixture
checks. The isolated checkout passed 36 preprocessing tests.

All cloud operations used Dayal's Earth Engine OAuth. Teammate asset access
and acceptance, Pulkit's geometry and the shared denominator agreement remain
pending. Dayal's producer audit and real reproduction passed.
