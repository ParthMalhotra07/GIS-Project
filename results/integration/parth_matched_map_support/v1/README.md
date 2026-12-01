# Matched map-support check v1

This read-only check downloads the exact-grid class maps and the `shared_contract_v2` 2020 `eligible` band from Earth Engine through the Python API. It checks every 30 m eligibility cell against Dayal's corrected cell table, then recomputes annual class counts, common-valid 2020–2025 transitions, and 2025 sensor-variant disagreement. It does not export or modify Earth Engine assets.

## Sources

- Shared eligibility: `projects/gis-landcover-bengaluru-515517/assets/final/shared_contract_v2/primary/qa_2020`
- LULC maps: the four exact asset IDs recorded in `matched_map_support.json`
- Canonical per-cell denominators: `results/prep/shared_contract_v2/reconciliation_v2/corrected_cell_eligibility.csv`
- Grid: EPSG:32643, 30 m, 1100 × 1120, transform `[30, 0, 776640, 0, -30, 1433340]`
- Producer commits: shared contract `af31de4c27a9d521ec47ca04b4d5f7f16469209e`; LULC v8 `4c0674800e4419725ca8f819c0e81505954f8ff3`

## Results

- Eligibility totals: 1,202,707 of 1,202,707 centres; 12,320/12,320 cell IDs; zero mismatching cells. The lattice has 12,211 nonempty and 109 empty cells.
- 2020 primary: built-up 1,031,066; vegetation 162,665; agriculture/barren 0; water 8,976.
- 2025 primary: built-up 90,396; vegetation 1,096,007; agriculture/barren 16,304; water 0.
- The common-valid primary transition matrix is in `matched_map_support.json`; its row and column totals reproduce the endpoint counts.
- 2025 class disagreement on pairwise common support: primary vs L8-only 3.48%; primary vs L9-only 4.13%; L8-only vs L9-only 7.14%.

## Limits and status

This confirms the mapped anomaly and the sensor sensitivity. It does not determine whether the mapped changes are real. AI-assisted imagery screening is not independent ground truth; independent dated-reference accuracy remains `blocked_not_evaluated`, and the map anomalies remain unresolved. This check covers eligibility, class masks and map transitions only. It does **not** complete the environmental-index/thermal matched-array rerun, 80% cell-level period support sensitivities, or hotspot/persistence rerun from issue #9. It does not change labels, maps, classes, the AOI, or the grid.

Reproduce with an authenticated Earth Engine Python API session:

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python analysis/parth_integration_qa/matched_map_support.py --output results/integration/parth_matched_map_support/v2
```

The runner refuses to overwrite an existing output directory.
