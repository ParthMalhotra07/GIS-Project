# Navya thermal statistics: navya_thermal_stats_v2_shared_contract_v2_lulc_v8

This is a regenerated, versioned release. Earlier thermal tables and manifests are preserved.

## Inputs and support

Annual environmental values are derived from the verified Dayal `shared_contract_v2` Landsat C2 L2 stack; class-temperature summaries use Parth's `lulc_v8` class assets. Inputs use January 1 inclusive through May 1 exclusive. Each cell uses its full aligned 300 m square and the shared binary 30 m centre predicate; no vector AOI intersection is used as a second pixel-inclusion rule. `source_scenes.csv` records all source scene IDs and acquisition dates; `source_scene_coverage.csv` records actual counts by month. The 2010 window contains no April scenes and was not widened.

The common-support regression means use pixels valid in all four environmental bands. Cells are retained at the historic 50% joint-validity threshold relative to each cell's actual eligible-centre count. Class temperature denominators use each class's valid LST and LULC support within the canonical AOI. Compared with the preserved archived outputs, this rerun uses Dayal's `shared_contract_v2` environmental stacks and Parth's `lulc_v8` maps. The 2025 primary environmental composite includes Landsat 8 and Landsat 9. Differences therefore reflect updated inputs as well as corrected support; they must not be attributed to the denominator correction alone.

Denominator verification compared all 12,320 cells against Dayal's corrected table: 1,202,707 eligible centres, 0 mismatches. The archived tables counted 1,202,711 per year; Dayal measured 46 differing cells per year, net +4 and absolute cell difference 230. The new tables use the corrected count.

A 30 m output grid does not imply independent 30 m thermal detail. LULC independent reference accuracy remains not evaluated; class-dependent results inherit the LULC release's reference limitations.

## Yearly coverage

See `coverage_by_band.csv` for per-year valid support by band and the common joint support. The `index_range_audit.csv` contains raw NDVI/NDBI/NDWI extrema, out-of-range counts, and minimum nonzero reflectance sums. The five-composite audit found 0 pixels outside [-1,1]; all raw values were retained without clipping.

## Retained cells and model fit

| Year | Retained cells | Total cells | R² | Moran's I |
|---:|---:|---:|---:|---:|
| 2005 | 12211 | 12320 | 0.6839 | 0.6701 |
| 2010 | 12211 | 12320 | 0.7375 | 0.6523 |
| 2015 | 12211 | 12320 | 0.6650 | 0.7105 |
| 2020 | 12211 | 12320 | 0.4331 | 0.7007 |
| 2025 | 12211 | 12320 | 0.6976 | 0.6115 |

## Class-temperature statistics

See `class_stats.csv` and `contrast.csv`; missing class support is represented as NA, never zero.

- 2005: built-up (1), 672127 valid pixels, 604.9143 km², mean 37.404497606531145 °C
- 2005: vegetation (2), 525818 valid pixels, 473.2362 km², mean 35.049390528231974 °C
- 2005: agriculture/barren (3), 0 valid pixels, 0.0000 km², mean NA °C
- 2005: water (4), 4724 valid pixels, 4.2516 km², mean 26.01591126662407 °C
- 2010: built-up (1), 598508 valid pixels, 538.6572 km², mean 35.59634334809825 °C
- 2010: vegetation (2), 601034 valid pixels, 540.9306 km², mean 34.100884955492724 °C
- 2010: agriculture/barren (3), 0 valid pixels, 0.0000 km², mean NA °C
- 2010: water (4), 3131 valid pixels, 2.8179 km², mean 26.58572595791861 °C
- 2015: built-up (1), 433866 valid pixels, 390.4794 km², mean 39.0569046790919 °C
- 2015: vegetation (2), 768841 valid pixels, 691.9569 km², mean 37.41505676498143 °C
- 2015: agriculture/barren (3), 0 valid pixels, 0.0000 km², mean NA °C
- 2015: water (4), 0 valid pixels, 0.0000 km², mean NA °C
- 2020: built-up (1), 1031066 valid pixels, 927.9594 km², mean 37.13556569066556 °C
- 2020: vegetation (2), 162665 valid pixels, 146.3985 km², mean 34.83336226339876 °C
- 2020: agriculture/barren (3), 0 valid pixels, 0.0000 km², mean NA °C
- 2020: water (4), 8976 valid pixels, 8.0784 km², mean 30.17839140071801 °C
- 2025: built-up (1), 90396 valid pixels, 81.3564 km², mean 37.531625663597474 °C
- 2025: vegetation (2), 1096007 valid pixels, 986.4063 km², mean 36.344714372140196 °C
- 2025: agriculture/barren (3), 16304 valid pixels, 14.6736 km², mean 30.318834129563726 °C
- 2025: water (4), 0 valid pixels, 0.0000 km², mean NA °C