# F10 mapped urban expansion backtest

The 2015→2020 training and 2020→2025 held-out workflow is implemented and fixture-tested against audited main `68c989accdcc0de7fe2db10d9cc478ba6ae59079`. The real release build stopped at the missing archived `lulc_2015.tif`. F01 independent classification validation remains a scientific blocker for both periods.

## Target and starting features

The primary positive outcome is at least 0.20 gross newly mapped built-up cover on the jointly valid start/end pixel footprint. G00 calculates gross gain from pixels that are non-built at the start and built at the end, weighted by their area inside the AOI. Net built-up change is exported separately. The 0.30 sensitivity labels use the same evaluable cells and frozen rankings. They do not enter tuning. Start eligibility requires at least 0.80 starting LULC coverage and 0.30 starting non-built fraction. Retrospective evaluation separately requires at least 0.80 joint coverage and 0.30 non-built on that joint starting support. Missing or independently excluded outcomes are recorded with reasons. Their absence leaves baseline eligibility and frozen scores intact.

The baseline ranks by distance to existing built-up cover, from each clipped cell's projected centroid, or an interior representative point if the centroid falls outside its geometry, to a valid existing 30 m built-pixel centre. It pins the two baseline raster checksums. The search uses available in-AOI pixels and caps distances at 1,200 m. All cells without observed built cover in that search tie at the cap. Edge cells and missing class support can reduce the observed search footprint. The models use this distance, a found-within-cap indicator, starting class fractions and support, and the valid-area-weighted built fraction of neighboring cells within 900 m. All feature timestamps are the corresponding baseline year. This version uses neither road nor spectral or elevation covariates.

## Evaluation design

F09 and F10 share the freeze, spatial evaluation and rank metric engine. F10 uses projected 4.8 km blocks and buffers fit cells 2.4 km from held-out geography and cross-validation locations. This guard covers twice the larger feature search radius in the versioned config. Holdout blocks are chosen with a seeded ordering independent of outcomes. Logistic Regression and Random Forest use fold-local transforms and a small AP-based search on historical folds. The fit reports insufficient support if the class requirement fails. Geometry and group IDs must match across periods.

The preparation command produces separate history and 2025 outcome packets. Hold the outcomes out of reach while freezing models and scores. Evaluation joins by cell ID and checks release, QA and configuration identity. It compares all methods on the same evaluable cells and reports the repeated-location full temporal cohort separately from strict held-out blocks. Outputs include dates, gross and net results, support counts, QA flags, score and rank fields, AP, prevalence, top-decile metrics and optional geographic block intervals. Audited example IDs come from the predeclared top-decile cut. Scores are relative susceptibility. Only the two historical conversion intervals are evaluated.

## Evidence gate and execution

Parth and independent reviewers must provide the archived 2015/2020/2025 aligned_v4 class TIFFs, masks and per-period F01 evidence. The raw TIFFs must match `config/upgrade_growth_inputs.json`. The review JSON carries `feature: F01`, the exact G00 `input_manifest_sha256`, `release_id`, `grid_id`, `is_fixture: false` and `validation_status: validated`. For each required period, record `period_start`, `period_end`, `status: validated`, `reviewer`, `evidence`, `preapproved_criteria`, positive independent `independent_class_support` and `independent_transition_support` counts, and `excluded_cell_ids`. The team must agree its classification and transition pass criteria before opening the final audit labels. The current F01 screening outputs remain blocked, so a real review with these fields is still missing.

```sh
python -m analysis.upgrade build-features \
  --config config/upgrade_growth_inputs.json --output results/upgrade/upgrade-growth-classification-v1

python -m analysis.upgrade prepare-growth \
  --release results/upgrade/upgrade-growth-classification-v1 \
  --config config/upgrade_growth_backtest.json --review /path/to/f01-independent-review.json \
  --output results/upgrade/growth-packets-v1

python -m analysis.upgrade freeze-growth \
  --training results/upgrade/growth-packets-v1/training --output results/upgrade/growth-frozen-v1

python -m analysis.upgrade evaluate-growth \
  --frozen results/upgrade/growth-frozen-v1 --outcomes results/upgrade/growth-packets-v1/outcomes \
  --output results/upgrade/growth-backtest-v1
```

The three commands prepare independent packets, freeze score and model artifacts, and export `growth_backtest.csv`, `growth_metrics.json`, a precision-recall figure, observed/ranked GeoJSON and checksummed provenance. Historical and later cohorts record start exclusions, positive and negative counts, missing outcomes and QA-excluded outcomes. The real attempt recorded `missing_classification_release` and `classification_validation` in `/private/tmp/gis-f10-real-status/growth_metrics.json`.

## Fixture verification

In one pixel fixture, two jointly valid pixels became built and two became non-built. Gross gain was 2/7 with zero net change. A further gain pixel invalid at one date did not enter either calculation. The full CLI fixture withheld the 2025 packet during training and reopened it after freezing. It yielded 30 start-eligible cells, 29 evaluable cells, 10 primary positives and six strictly held-out evaluable cells. At the stricter threshold, the fixture had zero positives and undefined AP. One cell with missing later coverage kept its score and received no observed label. The fixture also verified the native distance cap. These counts and calculations describe generated data. No real Bengaluru performance or 2030 map was produced.

The final Python suite passed 171 tests, including three F10 tests, with no failures or skips. It emitted 18 warnings from existing projection and hotspot dependencies. The Node preprocessing test file passed. Fixture outputs are under `/private/tmp/gis-growth-final/test_growth_cli_freezes_withou0/`.
