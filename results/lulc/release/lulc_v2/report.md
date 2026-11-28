# LULC quality and release audit — `lulc_v2`

Baseline label rows: 200; unique anchor sites: 40.
All baseline labels are spectral-derived development labels. Repeated year rows are not independent geographic references.

## Baseline provenance

Stored metrics commit: `cc94229417d899ad3ce494fafc5f324c02e018b6`.
Stored model-selection commit: `4a57879e5372c4625a95be6e4e52ba80a97201fe`.
The historic metric files do not record the exact imagery scene list or a producer release ID, so the old metrics cannot be conclusively bound to a specific export. The old input release is recorded as unknown rather than inferred.
The current producer manifest lacks sensor/scene/date metadata, and `config/grid.json` still carries the conflicting April 1 end date. The LULC adapter leaves shared config untouched, applies the agreed January 1–May 1 exclusive window, and records actual Landsat scene metadata in the new release.

## Accuracy gate

The RF metrics in `accuracy_uncertainty.csv` retain their 95% Wilson intervals and per-class test support. They are development-only evidence. Independent real-world accuracy is blocked/not evaluated because this checkout contains no independent dated reference set. A year/class metric is undefined when its reference support is zero.

### Annual and class gates

- **2005 overall:** 17/20 correct; OA=0.850 (95% Wilson 0.640–0.948).
  - Class 1 built-up: reference n=9, predicted n=10, PA=1.000, UA=0.900; gate `development_only_independent_accuracy_blocked`.
  - Class 2 vegetation: reference n=9, predicted n=10, PA=0.889, UA=0.800; gate `development_only_independent_accuracy_blocked`.
  - Class 3 agriculture/barren: reference n=1, predicted n=0, PA=0.000, UA=undefined; gate `development_only_low_support_independent_accuracy_blocked`.
  - Class 4 water: reference n=1, predicted n=0, PA=0.000, UA=undefined; gate `development_only_low_support_independent_accuracy_blocked`.
- **2010 overall:** 17/20 correct; OA=0.850 (95% Wilson 0.640–0.948).
  - Class 1 built-up: reference n=10, predicted n=9, PA=0.800, UA=0.889; gate `development_only_independent_accuracy_blocked`.
  - Class 2 vegetation: reference n=9, predicted n=11, PA=1.000, UA=0.818; gate `development_only_independent_accuracy_blocked`.
  - Class 3 agriculture/barren: reference n=0, predicted n=0, PA=undefined, UA=undefined; gate `undefined_zero_reference_support_independent_accuracy_blocked`.
  - Class 4 water: reference n=1, predicted n=0, PA=0.000, UA=undefined; gate `development_only_low_support_independent_accuracy_blocked`.
- **2015 overall:** 18/20 correct; OA=0.900 (95% Wilson 0.699–0.972).
  - Class 1 built-up: reference n=9, predicted n=9, PA=0.889, UA=0.889; gate `development_only_independent_accuracy_blocked`.
  - Class 2 vegetation: reference n=10, predicted n=11, PA=1.000, UA=0.909; gate `development_only_independent_accuracy_blocked`.
  - Class 3 agriculture/barren: reference n=1, predicted n=0, PA=0.000, UA=undefined; gate `development_only_low_support_independent_accuracy_blocked`.
  - Class 4 water: reference n=0, predicted n=0, PA=undefined, UA=undefined; gate `undefined_zero_reference_support_independent_accuracy_blocked`.
- **2020 overall:** 14/20 correct; OA=0.700 (95% Wilson 0.481–0.855).
  - Class 1 built-up: reference n=13, predicted n=18, PA=1.000, UA=0.722; gate `development_only_independent_accuracy_blocked`.
  - Class 2 vegetation: reference n=6, predicted n=1, PA=0.167, UA=1.000; gate `development_only_independent_accuracy_blocked`.
  - Class 3 agriculture/barren: reference n=0, predicted n=1, PA=undefined, UA=0.000; gate `undefined_zero_reference_support_independent_accuracy_blocked`.
  - Class 4 water: reference n=1, predicted n=0, PA=0.000, UA=undefined; gate `development_only_low_support_independent_accuracy_blocked`.
- **2025 overall:** 14/20 correct; OA=0.700 (95% Wilson 0.481–0.855).
  - Class 1 built-up: reference n=7, predicted n=5, PA=0.571, UA=0.800; gate `development_only_independent_accuracy_blocked`.
  - Class 2 vegetation: reference n=11, predicted n=12, PA=0.818, UA=0.750; gate `development_only_independent_accuracy_blocked`.
  - Class 3 agriculture/barren: reference n=2, predicted n=3, PA=0.500, UA=0.333; gate `development_only_low_support_independent_accuracy_blocked`.
  - Class 4 water: reference n=0, predicted n=0, PA=undefined, UA=undefined; gate `undefined_zero_reference_support_independent_accuracy_blocked`.

## Historic map change review

The existing aligned_v4 2020 and 2025 assets were reopened and checked against the shared 30 m grid. Class areas are compared on the same pixels valid in both years; each class fraction uses the documented support denominator. `historic_map_audit.json` records pixel-center AOI count, common support, 50/80/90% coverage checks, per-class counts, area deltas, and transition counts.
Anomaly flags are requests for review, not corrections. No independent dated reference evidence is available, so flags remain unreviewed with insufficient reference.

## LULC-specific quality gate

The `lulc_v2` release is pending exports and reopen validation for CRS, affine transform, dimensions, class band/codes, nodata, source properties, and sampled values.
The 2025 L8+L9, L8-only, and L9-only comparison is recorded on common valid pixels.

## Independent reference audit

Fill `reference_audit_template.csv` only with dated, licensed, independently interpreted evidence. Do not reuse the current spectral labels as independent truth.

## Mask and scaling references

Collection 2 QA_PIXEL/QA_RADSAT definitions follow the [USGS QA band reference](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands). The SR scale and offset follow the [Earth Engine Landsat 8 Collection 2 Level 2 catalog](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2).
