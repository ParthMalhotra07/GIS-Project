# LULC v8 handoff

Release: `lulc_v8`  
Supersedes: `lulc_v7` (the v7 release and assets remain preserved)  
Producing code commit: `4c0674800e4419725ca8f819c0e81505954f8ff3`  
Shared producer: `shared_contract_v2`, Dayal commit `af31de4c27a9d521ec47ca04b4d5f7f16469209e`

## Assets

| Year / variant | Earth Engine asset |
| --- | --- |
| 2005 primary | `projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2005` |
| 2010 primary | `projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2010` |
| 2015 primary | `projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2015` |
| 2020 primary | `projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2020` |
| 2025 L8+L9 primary | `projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2025_primary` |
| 2025 L8 only | `projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2025_l8_only` |
| 2025 L9 only | `projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2025_l9_only` |

Drive GeoTIFFs are in `GIS_LULC_ALIGNED_V4` with names `lulc_v8_lulc_<year>[variant].tif`; exact file IDs are recorded in `verification.json`.

## What changed and verification

- The LULC optical observations now use the shared joint six-band saturation/source-mask rule, followed by the fixed sensor-aware QA mask. The agreed January 1 inclusive to May 1 exclusive window and year/sensor rules were retained.
- The LULC adapter validates the shared v2 contract, manifest and all seven scene inventories. The LULC scenes matched the producer's IDs, acquisition dates, processing level and counts for all seven year/variant inputs. This proves source-scene parity; it does not assert pixelwise equality of separate products.
- All 14 Earth Engine and Drive tasks completed. Reopened assets and GeoTIFFs passed checks for band/class codes, nodata, CRS, affine transform, dimensions, source properties and sampled values. See `verification.json`.
- Valid pixel counts: 2005 1,202,669; 2010 1,202,673; 2015 1,202,707; 2020 1,202,707; 2025 primary 1,202,707; L8 only 1,202,707; L9 only 1,202,692.
- Frozen model family: SVM, selected by training-only GroupKFold (mean CV OA 0.67). Held-out annual OA is development-only: 0.45, 0.70, 0.80, 0.65 and 0.60 for 2005–2025. Independent accuracy remains `blocked_not_evaluated`; labels are spectral-derived and no independent dated reference set is available.

## Consumer guidance

Use only the `lulc_v8` asset IDs above for new downstream comparisons. Keep annual fractions on each year's valid pixels and period comparisons on common valid pixels. Do not treat the map as independently accuracy-validated. The 2020–2025 built-up decline and water disappearance remain flagged for review, not corrected. The Dayal/Navya 46-cell thermal eligibility discrepancy is outside this LULC release and remains unresolved by this work.
