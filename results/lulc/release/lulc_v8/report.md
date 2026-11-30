# LULC quality and release audit — `lulc_v8`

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

## New release classifier evidence (`lulc_v8`)

The frozen model family is **SVM**, selected with training-only GroupKFold by spatial block (mean CV OA 0.670); annual held-out test data were not used for selection.
The released map pipeline uses Earth Engine libsvm with the fitted StandardScaler, RBF kernel, C=1, and the corresponding `gamma=scale` value. The held-out metrics below are the frozen scikit-learn pipeline development metrics; they are not independent ground-truth accuracy and are not a claim of exact implementation equivalence between libraries.

### Held-out development metrics and class support

- **2005:** 9/20 correct; OA=0.450 (95% Wilson 0.258–0.658).
  - Class 1 built-up: test support=9, predicted support=20, producer accuracy=1.000 (95% CI 0.701–1.000), user accuracy=0.450 (95% CI 0.258–0.658).
  - Class 2 vegetation: test support=9, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.299), user accuracy=undefined.
  - Class 3 agriculture/barren: test support=1, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.793), user accuracy=undefined.
  - Class 4 water: test support=1, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.793), user accuracy=undefined.
- **2010:** 14/20 correct; OA=0.700 (95% Wilson 0.481–0.855).
  - Class 1 built-up: test support=10, predicted support=12, producer accuracy=0.800 (95% CI 0.490–0.943), user accuracy=0.667 (95% CI 0.391–0.862).
  - Class 2 vegetation: test support=9, predicted support=8, producer accuracy=0.667 (95% CI 0.354–0.879), user accuracy=0.750 (95% CI 0.409–0.928).
  - Class 3 agriculture/barren: test support=0, predicted support=0, producer accuracy=undefined, user accuracy=undefined.
  - Class 4 water: test support=1, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.793), user accuracy=undefined.
- **2015:** 16/20 correct; OA=0.800 (95% Wilson 0.584–0.919).
  - Class 1 built-up: test support=9, predicted support=9, producer accuracy=0.778 (95% CI 0.453–0.937), user accuracy=0.778 (95% CI 0.453–0.937).
  - Class 2 vegetation: test support=10, predicted support=11, producer accuracy=0.900 (95% CI 0.596–0.982), user accuracy=0.818 (95% CI 0.523–0.949).
  - Class 3 agriculture/barren: test support=1, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.793), user accuracy=undefined.
  - Class 4 water: test support=0, predicted support=0, producer accuracy=undefined, user accuracy=undefined.
- **2020:** 13/20 correct; OA=0.650 (95% Wilson 0.433–0.819).
  - Class 1 built-up: test support=13, predicted support=20, producer accuracy=1.000 (95% CI 0.772–1.000), user accuracy=0.650 (95% CI 0.433–0.819).
  - Class 2 vegetation: test support=6, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.390), user accuracy=undefined.
  - Class 3 agriculture/barren: test support=0, predicted support=0, producer accuracy=undefined, user accuracy=undefined.
  - Class 4 water: test support=1, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.793), user accuracy=undefined.
- **2025:** 12/20 correct; OA=0.600 (95% Wilson 0.387–0.781).
  - Class 1 built-up: test support=7, predicted support=0, producer accuracy=0.000 (95% CI 0.000–0.354), user accuracy=undefined.
  - Class 2 vegetation: test support=11, predicted support=19, producer accuracy=1.000 (95% CI 0.741–1.000), user accuracy=0.579 (95% CI 0.363–0.769).
  - Class 3 agriculture/barren: test support=2, predicted support=1, producer accuracy=0.500 (95% CI 0.095–0.905), user accuracy=1.000 (95% CI 0.206–1.000).
  - Class 4 water: test support=0, predicted support=0, producer accuracy=undefined, user accuracy=undefined.

The reference audit template contains mapped classes for 200 site-year rows. Independent interpretation/source fields remain blank; independent accuracy is `blocked_not_evaluated`.

### Map coverage by year

- **2005:** 1,202,669/1,202,707 AOI pixel centers valid (99.9968%); classes {"1": 672127, "2": 525818, "3": 0, "4": 4724}.
- **2010:** 1,202,673/1,202,707 AOI pixel centers valid (99.9972%); classes {"1": 598508, "2": 601034, "3": 0, "4": 3131}.
- **2015:** 1,202,707/1,202,707 AOI pixel centers valid (100.0000%); classes {"1": 433866, "2": 768841, "3": 0, "4": 0}.
- **2020:** 1,202,707/1,202,707 AOI pixel centers valid (100.0000%); classes {"1": 1031066, "2": 162665, "3": 0, "4": 8976}.
- **2025:** 1,202,707/1,202,707 AOI pixel centers valid (100.0000%); classes {"1": 90396, "2": 1096007, "3": 16304, "4": 0}.

Year/class sample support is limited and not geographically independent across years: the labels contain 40 anchor sites repeated over five years (200 site-year rows). Class support gaps leave some metrics undefined; no classifier is declared high accuracy from these labels.

## Historic map change review

The existing aligned_v4 2020 and 2025 assets were reopened and checked against the shared 30 m grid. Class areas are compared on the same pixels valid in both years; each class fraction uses the documented support denominator. `historic_map_audit.json` records pixel-center AOI count, common support, 50/80/90% coverage checks, per-class counts, area deltas, and transition counts.
Anomaly flags are requests for review, not corrections. A cross-source diagnostic is recorded in `anomaly_cross_sensor_review.json`; it is independent-product evidence, not human-interpreted ground truth.

### Cross-source review of 2020–2025 anomalies

On the exact 1,202,707 eligible AOI pixel-centre grid, ESA WorldCover v100 (2020) mapped 267,620 built-up and 7,137 water centres; v200 (2021) mapped 280,380 built-up and 8,912 water centres. Dynamic World January–April label modes mapped 525,026 built-up and 12,981 water centres in 2020, and 614,564 built-up and 20,458 water centres in 2025.

LULC v8 instead maps built-up from 1,031,066 to 90,396 centres (-91.23%) and water from 8,976 to zero. Its 935,084 built-up→vegetation transitions are not reproduced by the Dynamic World 2020→2025 seasonal modes (14,511 built-up→vegetation centres); Dynamic World built-up→built-up is 499,730 centres. This independent-sensor/product comparison materially contradicts the mapped collapse and water disappearance.

This review identifies a serious unresolved map anomaly; it does not establish which map is correct. ESA WorldCover 2021 is not a 2025 reference, and Dynamic World is an automated Sentinel-2 product rather than independent human interpretation. No class labels or maps were changed. The anomaly remains unresolved pending dated, higher-resolution interpretation, independent review and probability-sample accuracy assessment.

### AI-assisted visual screening (v1)

AI-assisted visual screening complete; anomalies remain unresolved. A seeded (20261130) sample of 30 eligible AOI pixel centres (12 built-up→vegetation, 8 water→non-water, 5 stable built-up, 5 stable vegetation) was screened against dated very-high-resolution captures (Esri World Imagery Wayback; capture dates 2020-01-28 to 2020-02-29 for all points and 2025-02-03 to 2025-02-13 for 29 of 30, recorded per point). Built-up→vegetation: 0 supported, 12 contradicted, 0 uncertain. Water→non-water: 1 supported, 6 contradicted, 1 uncertain. Stable controls: 5 supported, 3 contradicted, 2 uncertain. Overall: 6 supported, 21 contradicted, 3 uncertain. Records, validation and limitations are in `anomaly_screening_v1/`.
The 20 anomaly points are a targeted, non-probability sample; they cannot estimate map accuracy or area and do not represent all changed pixels. One control (`stable_builtup_control_02`) has a 2024-05-01 capture instead of 2025 and is excluded from 2025-specific conclusions. The labels are AI interpretations, not ground truth or human review. Independent dated-reference accuracy remains `blocked_not_evaluated`; no maps or class labels were changed.

## LULC-specific quality gate

The `lulc_v8` exports were validated: 14 tasks completed, EE asset validation `passed`, Drive GeoTIFF validation `passed`. The independent accuracy gate remains `export_validated_accuracy_gate_blocked`.
The 2025 L8+L9, L8-only, and L9-only comparison is recorded on common valid pixels.

### New release 2020–2025 built-up comparison

Common support: 1,202,707/1,202,707 eligible pixel centers (100.0000%; 50/80/90% checks: {'0.5': True, '0.8': True, '0.9': True}).
Built-up: 1,031,066 to 90,396 pixels; change -940,670 pixels / -846,603,000 m² (-91.23%). This is an anomaly flag awaiting independent review, not a correction.
Transition review: built-up→vegetation 935,084 pixels; vegetation→built-up 3,223. Water changes from 8,976 to 0 pixels, and agriculture/barren from 0 to 16,304. These remain unreviewed flags, not map corrections.

### 2025 sensor sensitivity

Primary sensors: ['LC08', 'LC09']; sensitivity variants: {'l8_only': ['LC08'], 'l9_only': ['LC09']}. Common support: {'primary': 1202692, 'l8_only': 1202692, 'l9_only': 1202692} pixel centers (99.9988% joint coverage).
Class area deltas on common support (variant minus primary, m²): {"l8_only": {"1": 28302300, "2": -28480500, "3": 178200, "4": 0}, "l9_only": {"1": -29366100, "2": 28914300, "3": 451800, "4": 0}}
Class-map disagreements on common support (pixels): {"l8_only_vs_l9_only": 85926, "primary_vs_l8_only": 41879, "primary_vs_l9_only": 49678}

## Independent reference audit

Fill `reference_audit_template.csv` only with dated, licensed, independently interpreted evidence. Do not reuse the current spectral labels as independent truth.

## Mask and scaling references

Collection 2 QA_PIXEL/QA_RADSAT definitions follow the [USGS QA band reference](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands). The SR scale and offset follow the [Earth Engine Landsat 8 Collection 2 Level 2 catalog](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2).
