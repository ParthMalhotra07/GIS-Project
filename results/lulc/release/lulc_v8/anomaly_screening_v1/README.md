# LULC v8 anomaly screening — v1 (AI-assisted visual screening)

**Status: AI-assisted visual screening complete; anomalies remain unresolved.**
Independent dated-reference accuracy remains `blocked_not_evaluated`. The AI
labels are not ground truth and not human review. No map or class label was
changed.

## Files

| File | Content |
|---|---|
| `../anomaly_screening_sample.csv` | Generated sample (PR #10, `gee/lulc/sample_anomaly_review.py`, seed 20261130). Unchanged. |
| `screening_results.csv` | The same 30 rows with imagery and screening fields filled. Adds `screening_result`, `cell_row`, `cell_col` and `view_zoom`. |
| `independent_draw_raw.csv` | Raw export from a separate Earth Engine Code Editor draw (same seed and rules), kept as-is. Its `x`/`y` are grid pixel indices. |
| `validation.json` | Output of `gee/lulc/validate_anomaly_screening.py` (re-run with `--check`). |

`gee/lulc/sample_anomaly_review.py` now documents the water stratum as codes
41/42/43, not 43, and refuses a sampled code outside its stratum. The sampled
points and the generated CSV are unchanged.

## Sample design: what it can and cannot show

There are 30 points, stratified on **mapped** v8 classes: 12 built-up→vegetation
(code 12), 8 water→non-water, 5 stable built-up (code 11) and 5 stable
vegetation (code 22). The water stratum pools codes 41, 42 and 43, and each row
keeps its actual code: 2 rows are 42 (water→vegetation) and 6 are 43
(water→agriculture/barren). None fell in code 41. The **20 anomaly
points are a targeted, non-probability sample.** The strata cover very
different numbers of pixels (935,084, 8,976, 87,084 and 158,145 eligible
centres), and the points are not weighted. The results show whether the
mapped anomalies hold up at the sampled locations. They **cannot estimate map
accuracy or area, and do not represent all changed pixels.**

## Validation (`validation.json`: pass)

- 30 unique `sample_id` values, with stratum sizes 12/8/5/5.
- IDs, order, strata, transition codes, map classes and exact coordinates
  equal the generated sample.
- Coordinates, map classes and pixel indices equal the independent
  same-seed draw.
- `cell_row`/`cell_col` equal a pyproj reprojection of each lon/lat on the
  confirmed grid (EPSG:32643, 30 m, origin 776640 / 1433340).
- Each transition code equals 10 × class_2020 + class_2025 and is allowed for
  its stratum (water keeps 41/42/43).
- All screening fields are filled, with valid legend and result values and
  ISO capture dates. Each source column names the Wayback release and id,
  provider, sensor and resolution, and no capture date equals its release date.

## Imagery dates

`imagery_2020_date` and `imagery_2025_date` are **capture dates**, taken from
the Esri World Imagery Wayback metadata service at each point. The Wayback
release dates (2020-12-16, id 29260; 2025-12-18, id 13192) appear only in the
`source_*` columns and are **not** capture dates. Captures run from 2020-01-28
to 2020-02-29 and from 2025-02-03 to 2025-02-13 (Maxar/Vantor WorldView-2/-3
and GeoEye-1, 0.31–0.5 m), inside the January–April window.

**Temporal mismatch:** `stable_builtup_control_02` has no 2025 capture; its
latest image is **2024-05-01**. Its result rests on the 2020 capture, and it
is excluded from every 2025-specific statement.

*Addendum (2026-12-01):* a later Wayback release (2026-11-18, id 3692) holds a
**2025-08-03** WorldView-3 capture here, showing a new road corridor under
construction through the cell. That is outside the January–April window and
after the 2025 composite period, so it is context only. It does not change the
row, the flag or the counts, and the point stays excluded from 2025-specific
conclusions.

## Counts (recomputed by the validator)

| Stratum | n | Supported | Contradicted | Uncertain |
|---|---:|---:|---:|---:|
| Built-up → vegetation | 12 | 0 | 12 | 0 |
| Water → non-water | 8 | 1 | 6 | 1 |
| Stable controls (built-up 5 + vegetation 5) | 10 | 5 | 3 | 2 |
| **Overall** | **30** | **6** | **21** | **3** |

## What the screening indicates (at sampled points only)

- Of the 17 points mapped built-up in 2020, only 1 shows built-up cover in its
  2020 capture (`stable_builtup_control_03`). The other 16 look like
  fields, fallow or bare ground, quarry yards and cleared land, which fits
  dry-season bare soil being mapped as built-up. Two points
  (`builtup_to_vegetation_08`, `_11`) gained buildings by 2025, the opposite
  of the mapped change.
- Six of the eight water points are still a water body in their February 2025
  captures, two of them with floating vegetation. `water_to_nonwater_07`
  (mapped water in 2020) is a high-rise building and its shadow.
  `water_to_nonwater_04` is the one supported loss of water.
- These match PR #10's product comparison (ESA WorldCover / Dynamic World).
  They suggest likely causes; they do not establish them.

## Limitations

The labels are AI interpretations of a roughly 30 m box on single-date, very
high-resolution images, compared with a January–April 30 m Landsat composite.
Mixed cells, shadows, floating vegetation and off-nadir lean (positional
offsets of a few metres) all add uncertainty. Each label records its own
confidence. A person who didn't make the maps should review the labels before
anyone relies on them.
