# LULC v8 accuracy reference — v1 (AI-assisted reference interpretation)

**Status:** the reference sample and its interpretation are complete for 2020
and 2025. Accuracy estimates are **blocked** until map classes are attached
(`extract_map_classes_code_editor.js` needs Earth Engine). 2005, 2010 and 2015
are **not evaluated** because there isn't enough dated reference imagery.
Every reference label is an **AI-assisted reference interpretation**, not
human review or verified ground truth. The project's formal independent
dated-reference accuracy status therefore stays `blocked_not_evaluated`.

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

## Results available now (`accuracy_estimates.json`)

Design-based class shares from the reference sample (SRS, ± standard error),
next to the mapped shares on valid support:

| Class | 2020 reference | 2020 map | 2025 reference | 2025 map |
|---|---:|---:|---:|---:|
| Built-up | 0.167 ± 0.022 | 0.857 | 0.267 ± 0.026 | 0.075 |
| Vegetation | 0.333 ± 0.027 | 0.135 | 0.370 ± 0.028 | 0.911 |
| Agriculture/barren | 0.467 ± 0.029 | 0.000 | 0.330 ± 0.027 | 0.014 |
| Water | 0.033 ± 0.010 | 0.007 | 0.033 ± 0.010 | 0.000 |

Agreement can't exceed the overlap of these shares. The implied upper bounds
on overall accuracy are about **0.31 (2020)** and **0.46 (2025)**, as point
values that inherit the sampling error above. These are bounds, not accuracy
estimates. By the AI-assisted reference, built-up land *rose* from roughly 17%
to 27% of the corridor rather than collapsing, and agriculture/barren, which
the v8 map almost never assigns, is the largest class in 2020.

## Remaining step: attach map classes and estimate

1. Paste `extract_map_classes_code_editor.js` into the Earth Engine Code
   Editor (project `gis-landcover-bengaluru-515517`), run it, and export the
   CSV. Save it here as `map_classes.csv`.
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
  reference accuracy.
