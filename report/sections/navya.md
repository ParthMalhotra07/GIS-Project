# Surface temperature and spectral-index analysis

## Methods

Daytime clear-sky land-surface temperature was converted from kelvin to Celsius once. NDVI, NDBI and open-water NDWI were calculated from already-scaled Landsat reflectance with explicit ratios. Exact zero denominators are nodata; negative reflectance and nonzero negative sums are retained. Each output band keeps its own validity mask.

Five annual composites use Landsat Collection 2 Level 2 scenes from January 1 through May 1 (January–April), with fill, dilated-cloud, cirrus, cloud, shadow, snow and saturation pixels masked. Exports use EPSG:32643, 30 m, 1100×1120 and transform [30,0,776640,0,-30,1433340].

Regression uses the same jointly valid pixels for all four environmental bands. Each 300 m cell is aligned to 10×10 source pixels; cells are retained when joint validity is at least 50% of eligible in-AOI pixel centers. Class-temperature summaries use each class's own valid temperature denominator. The surface heat contrast is mean built-up minus mean vegetation.

## Annual coverage and quantiles

| Year | Scenes | Band | Valid fraction | Min | P2 | Median | P98 | Max |
|---:|---:|---|---:|---:|---:|---:|---:|---:|
| 2005 | 10 | lst_c | 0.999969 | 23.535 | 29.816 | 36.437 | 42.436 | 48.915 |
| 2005 | 10 | ndvi | 0.999969 | -0.459 | 0.121 | 0.293 | 0.551 | 0.823 |
| 2005 | 10 | ndbi | 0.999969 | -0.859 | -0.230 | 0.098 | 0.222 | 0.530 |
| 2005 | 10 | ndwi | 0.999969 | -0.759 | -0.566 | -0.402 | -0.199 | 0.525 |
| 2010 | 7 | lst_c | 0.999972 | 20.740 | 28.561 | 34.938 | 40.061 | 49.658 |
| 2010 | 7 | ndvi | 0.999972 | -0.425 | 0.114 | 0.324 | 0.590 | 0.849 |
| 2010 | 7 | ndbi | 0.999972 | -0.837 | -0.269 | 0.082 | 0.215 | 0.616 |
| 2010 | 7 | ndwi | 0.999972 | -0.790 | -0.582 | -0.410 | -0.160 | 0.493 |
| 2015 | 9 | lst_c | 1.000000 | 22.140 | 32.565 | 38.187 | 42.310 | 52.454 |
| 2015 | 9 | ndvi | 1.000000 | -0.545 | 0.129 | 0.340 | 0.644 | 0.903 |
| 2015 | 9 | ndbi | 1.000000 | -0.892 | -0.246 | 0.066 | 0.191 | 0.362 |
| 2015 | 9 | ndwi | 1.000000 | -0.821 | -0.644 | -0.457 | -0.207 | 0.645 |
| 2020 | 8 | lst_c | 1.000000 | 21.444 | 30.563 | 36.688 | 42.437 | 49.526 |
| 2020 | 8 | ndvi | 1.000000 | -0.579 | 0.113 | 0.332 | 0.645 | 0.900 |
| 2020 | 8 | ndbi | 1.000000 | -0.778 | -0.238 | 0.066 | 0.176 | 0.383 |
| 2020 | 8 | ndwi | 1.000000 | -0.829 | -0.644 | -0.457 | -0.192 | 0.685 |
| 2025 | 12 | lst_c | 0.999988 | 20.032 | 31.187 | 36.688 | 42.311 | 51.201 |
| 2025 | 12 | ndvi | 0.999988 | -0.630 | 0.121 | 0.395 | 0.691 | 1.285 |
| 2025 | 12 | ndbi | 0.999988 | -0.794 | -0.293 | 0.027 | 0.176 | 0.470 |
| 2025 | 12 | ndwi | 0.999988 | -1.171 | -0.652 | -0.480 | -0.176 | 0.701 |

Observation-count percentiles by year are in results/thermal/validation_final.json; per-band counts and value summaries are in results/thermal/coverage.csv.

## Cell relationships

| Year | Cells total | Retained | R² | Intercept | NDVI coef. | NDBI coef. | NDWI coef. | Condition no. | Moran's I |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2005 | 12320 | 12211 | 0.6842 | 31.376 | -37.551 | 14.453 | -38.766 | 88.862 | 0.670 |
| 2010 | 12320 | 12211 | 0.7376 | 30.634 | -42.386 | 10.351 | -43.727 | 99.487 | 0.652 |
| 2015 | 12320 | 12211 | 0.6651 | 34.723 | -34.722 | 6.402 | -33.880 | 82.202 | 0.710 |
| 2020 | 12320 | 12211 | 0.4331 | 34.435 | -42.046 | 2.103 | -37.649 | 86.160 | 0.701 |
| 2025 | 12320 | 12211 | 0.6345 | 33.553 | -26.539 | 13.850 | -29.853 | 77.309 | 0.706 |

Predictor correlations, single-index fallback fits when collinearity is high, residual diagnostics and exact retained-cell counts are in results/thermal/regression.csv and results/thermal/correlations.csv. Scatterplots are results/thermal/scatter_YYYY.png; cross-year cell-mean distributions are results/thermal/comparison_*.png.

## LULC class temperatures

| Year | Class | n valid | Valid area (km²) | Mean (°C) | Median (°C) | SD (°C) |
|---:|---|---:|---:|---:|---:|---:|
| 2005 | built-up (1) | 783879 | 705.4911 | 37.380 | 37.437 | 2.594 |
| 2005 | vegetation (2) | 403133 | 362.8197 | 34.549 | 34.562 | 2.676 |
| 2005 | agriculture/barren (3) | 1905 | 1.7145 | 35.603 | 35.554 | 3.863 |
| 2005 | water (4) | 13729 | 12.3561 | 28.711 | 28.060 | 3.630 |
| 2010 | built-up (1) | 658096 | 592.2864 | 35.603 | 35.812 | 2.793 |
| 2010 | vegetation (2) | 542612 | 488.3508 | 33.908 | 34.063 | 2.505 |
| 2010 | agriculture/barren (3) | 0 | 0.0000 | NA | NA | NA |
| 2010 | water (4) | 1942 | 1.7478 | 27.733 | 27.403 | 2.673 |
| 2015 | built-up (1) | 464685 | 418.2165 | 39.169 | 39.187 | 1.829 |
| 2015 | vegetation (2) | 671438 | 604.2942 | 37.353 | 37.688 | 2.397 |
| 2015 | agriculture/barren (3) | 66561 | 59.9049 | 36.495 | 36.437 | 1.752 |
| 2015 | water (4) | 0 | 0.0000 | NA | NA | NA |
| 2020 | built-up (1) | 740441 | 666.3969 | 37.534 | 37.436 | 2.589 |
| 2020 | vegetation (2) | 428378 | 385.5402 | 35.697 | 35.687 | 2.880 |
| 2020 | agriculture/barren (3) | 21626 | 19.4634 | 35.470 | 35.188 | 2.274 |
| 2020 | water (4) | 12239 | 11.0151 | 30.545 | 30.312 | 2.989 |
| 2025 | built-up (1) | 289748 | 260.7732 | 37.758 | 37.563 | 2.214 |
| 2025 | vegetation (2) | 791547 | 712.3923 | 36.720 | 36.688 | 2.521 |
| 2025 | agriculture/barren (3) | 121374 | 109.2366 | 34.560 | 34.812 | 2.833 |
| 2025 | water (4) | 0 | 0.0000 | NA | NA | NA |

## Built-up minus vegetation contrast

| Year | Built-up mean (°C) | Vegetation mean (°C) | Built-up valid km² | Vegetation valid km² | Contrast (°C) |
|---:|---:|---:|---:|---:|---:|
| 2005 | 37.380 | 34.549 | 705.4911 | 362.8197 | 2.831 |
| 2010 | 35.603 | 33.908 | 592.2864 | 488.3508 | 1.695 |
| 2015 | 39.169 | 37.353 | 418.2165 | 604.2942 | 1.816 |
| 2020 | 37.534 | 35.697 | 666.3969 | 385.5402 | 1.837 |
| 2025 | 37.758 | 36.720 | 260.7732 | 712.3923 | 1.038 |

## Limitations

These are clear-sky daytime surface-temperature associations, not air temperature or causal effects. Cross-year sensors and acquisition counts differ; valid footprints and observation-count summaries must accompany comparisons. The shared grid has a padded rectangular extent around the AOI. Residuals are spatially dependent; Moran's I is descriptive rather than an inferential correction. Class statistics inherit Parth's map error and label uncertainty. Exact-zero denominator masking does not remove near-zero sums; outliers should be reviewed before interpretation. No warmest-class claim is made when coverage is absent.
