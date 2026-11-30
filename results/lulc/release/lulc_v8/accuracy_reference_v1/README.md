# LULC v8 accuracy reference — v1 (AI-assisted reference interpretation)

**Status:** the 2020 and 2025 sample interpretations and map-class extraction
are complete. The resulting metrics are **agreement with AI-assisted reference
interpretations**, not validated map accuracy. Labels are not human-reviewed or
verified ground truth; the project's formal independent dated-reference
accuracy status therefore stays `blocked_not_evaluated`. 2005, 2010 and 2015
are **not evaluated** because there is not enough dated reference imagery.

## Design (`design.json`, `gee/lulc/draw_accuracy_sample.py`)

- **Frame:** all 1,202,707 eligible inclusive-AOI pixel centres of the
  confirmed EPSG:32643 30 m grid. The script rebuilds this frame from
  `config/` and checks the count before drawing.
- **Sample:** simple random sampling without replacement, n = 300, seed
  20261201. The same 300 locations are interpreted for each evaluated year.
- **Why n = 300:** the worst-case standard error of overall accuracy is
  √(0.25/300) ≈ 0.029, a 95% interval of about ±5.7 points per year. Under
  simple random sampling, rare mapped classes get few points. Class metrics
  are reported only with at least 20 supporting points.
- **Map-blind:** the sample was drawn and interpreted without reading the map,
  and the record has no map columns (a test enforces this). Map classes are
  attached only afterwards.
- **Kept separate from the anomaly sample:** none of the 30 targeted anomaly
  points (`../anomaly_screening_v1/`) is used here.

## Reference imagery

- **Source:** Esri World Imagery Wayback. For each point and year, the capture
  date, sensor, resolution and provider come from the Wayback metadata service
  at that location. Release IDs/dates are recorded separately, and release
  dates are not used as capture dates.
- **2020:** all 300 captures fall between 2020-01-28 and 2020-02-29
  (WorldView-2/-3, 0.31–0.5 m), via release 2020-12-16 (29260). For 61 points
  no zoom-18 tiles exist, so they were viewed at zoom 17.
- **2025:** all 300 captures fall between 2025-01-31 and 2025-03-28
  (WorldView-2/-3, GeoEye-1). Most come via release 2025-12-18 (13192); three
  points use release 2026-11-18 (3692), because the 2025-12-18 release only
  had a 2024 capture there.
- **2015 / 2010 / 2005:** the releases checked have no in-year capture for any
  of the 300 points in 2015 (captures are 2013/2016/2017), only 12 of 300 for
  2010 (mostly 2009/2011/2013), and nothing usable for 2005. These years are
  **not evaluated**.

## Interpretation (`reference_interpretation.csv`)

There are 600 rows (300 points × 2 years). Each row records the source,
release, capture date, resolution, sensor, view zoom, class, confidence
(high/medium/low), visible evidence and limitations. Each label is the
dominant cover of a roughly 30 m box. Built-up means buildings, roofed
structures (including sheds and polyhouses), paved roads and yards. Vegetation
means tree, shrub or dense grass canopy, including orchards and plantations.
Agriculture/barren means cultivated or fallow fields, bare soil, rock, cleared
or quarry ground, and sparse dry grass. Water means open water, including a
water surface covered by floating vegetation. Mixed cells get low confidence.
Confidence counts: 2020 is 88 high / 131 medium / 81 low; 2025 is 96 / 133 / 71.

## Exploratory agreement results (`accuracy_estimates.json`)

Design-based class shares from the reference sample (SRS, ± standard error),
next to the mapped shares on valid support:

| Class | 2020 reference | 2020 map | 2025 reference | 2025 map |
|---|---:|---:|---:|---:|
| Built-up | 0.167 ± 0.022 | 0.857 | 0.267 ± 0.026 | 0.075 |
| Vegetation | 0.333 ± 0.027 | 0.135 | 0.370 ± 0.028 | 0.911 |
| Agriculture/barren | 0.467 ± 0.029 | 0.000 | 0.330 ± 0.027 | 0.014 |
| Water | 0.033 ± 0.010 | 0.007 | 0.033 ± 0.010 | 0.000 |

The extracted map/reference confusion matrices yield **0.283 (2020)** and
**0.413 (2025)** overall agreement (bootstrap 95% intervals 0.233–0.337 and
0.357–0.470). These describe agreement with the AI-assisted labels only; they
are not formal accuracy estimates. The class-share-only upper bounds remain
about **0.31 (2020)** and **0.46 (2025)**. By the AI-assisted reference,
built-up is 17% in 2020 and 27% in 2025, while agriculture/barren is the
largest assigned class in 2020. This disagreement flags the maps and/or the
unvalidated AI interpretations for further review; it does not establish
which is correct.

## Reproduction

1. With Earth Engine Python API access, run
   `python gee/lulc/extract_accuracy_classes.py`. It reads the fixed 300-point
   sample, verifies each asset grid, preserves masked classes as -1, and writes
   `map_classes.csv` without overwriting an existing file. The equivalent
   Code Editor export is retained as
   `extract_map_classes_code_editor.js`.
2. Run `python gee/lulc/estimate_accuracy.py`. It writes confusion matrices,
   overall accuracy (with SE and bootstrap 95% CI), and user's and producer's
   accuracy where support allows, all labelled as agreement with the
   AI-assisted reference.

## Limitations

- The labels are AI interpretations, not human review. They are single-date
  very-high-resolution captures compared with a January–April 30 m Landsat
  composite.
- Positions can be off by a few metres. The 61 zoom-17 views and the soft
  images show less detail.
- Polyhouses/sheds and orchards are borderline classes, and how they're
  treated affects built-up and vegetation.
- Water is rare (n = 10 per year), so water metrics are unlikely to reach the
  support threshold.
- A person should review a subset before these figures are cited as
  reference accuracy. Independent dated-reference accuracy remains blocked.
