# F09 emerging heat hotspot backtest

The 2015→2020 training and 2020→2025 holdout workflow is implemented and fixture-tested on main at `68c989accdcc0de7fe2db10d9cc478ba6ae59079`. The real release build stopped at the missing `env_2005_lst_c.tif`. No real backtest performance or future scores were published.

## Target and frozen configuration

The outcome is emergence as a mapped statistically significant hot cluster during a five-year interval. The start cohort requires a non-hotspot with at least 80% valid thermal coverage, a definitive hotspot test, finite baseline LST and a finite baseline Gi* Z. A later missing label or insufficient thermal coverage excludes the outcome from evaluation while preserving any baseline score. Hotspot status is relative to the annual surface-temperature distribution, annual valid area and Gi* multiple-testing policy. These are clear-sky daytime satellite land-surface temperatures.

The core predictors are baseline LST, LST change from the immediately preceding observation, baseline Gi* Z and thermal coverage, fraction hot among the two preceding observations, and baseline LST and hotspot fractions in a 900 m neighborhood excluding the focal cell. Missing neighbors or missing required historical observations leave a null feature. Temporal provenance is written separately for every feature. NDVI and NDBI are optional and require spectral review and sufficient valid coverage and raw values in range. The baseline pair uses the same feature window across both periods. Elevation and LULC are omitted from this version.

Training uses 3.6 km projected spatial blocks. The model reserves every fifth block after seeded, outcome-independent hash ordering. It removes training cells within 1.8 km of reserved cells and removes training cells within the same buffer distance of spatial CV validation locations. The buffer is twice the feature radius. Both class counts must meet the configured minimum in every training and validation fold. Fold-local median imputation and scaling are fitted only on each fold's training rows. Logistic Regression tunes regularization and Random Forest tunes minimum leaf support using mean fold AP. Final fits use only the buffered historical training cohort. Group sizes, thresholds and the small search are proposed values frozen in the configuration.

The strict cohort is held out from model fitting and tuning. Annual Gi* statistics and labels were already estimated over the full study footprint, and temperatures remain spatially dependent. The full temporal cohort includes repeated locations. The summaries report training-cell and training-block overlap, the separately held-out geography, and per-fold class counts. One later interval limits transfer claims.

## Evidence gate and execution

The five-epoch G00 config pins the archived Navya Celsius TIFF checksums and the primary 300 m B=999, seed 42 annual hotspot run and its CSV. The B=4999 and 600 m outputs are separate sensitivities and are not mixed into this backtest. The [real input config](../../config/upgrade_heat_inputs.json) and existing transfer instructions require the five TIFFs in `GIS_DATA_DIR/consumers/pulkit/thermal/final/`. Navya and Pulkit need to review the source season, support, sensor comparability and annual Gi* consistency after reopening them. The real setup does not require the LULC inputs.

```sh
python -m analysis.upgrade build-features \
  --config config/upgrade_heat_inputs.json --output results/upgrade/upgrade-heat-five-epoch-v1

python -m analysis.upgrade prepare-heat \
  --release results/upgrade/upgrade-heat-five-epoch-v1 \
  --config config/upgrade_heat_backtest.json --review /path/to/f09-input-review.json \
  --output results/upgrade/heat-packets-v1

python -m analysis.upgrade freeze-heat \
  --training results/upgrade/heat-packets-v1/training --output results/upgrade/heat-frozen-v1

python -m analysis.upgrade evaluate-heat \
  --frozen results/upgrade/heat-frozen-v1 --outcomes results/upgrade/heat-packets-v1/outcomes \
  --output results/upgrade/heat-backtest-v1
```

The real review contains `validation_status` set to `validated`, `years` [2005, 2010, 2015, 2020, 2025], the exact `input_manifest_sha256`, `reviewer`, `thermal_evidence` and `comparable_hotspot_evidence`. Optional `validated_index_bands` of NDVI/NDBI in lowercase require `spectral_evidence` and raw G00 index-band support. The preparation step is a deterministic release split. Keep the outcomes packet inaccessible during modelling. The freeze step reads only the historical packet, writes scores independently of future outcome coverage, and saves an immutable-by-checksum score table, fitted model artifact and spatial fold provenance to a new directory. Evaluation verifies the outcome packet's release and configuration, then joins it to frozen scores by cell ID. It does not load or refit models.

## Metrics and outputs

Both models and the starting-LST and starting-Gi* baselines use the same eligible, evaluable cohort. AP weights precision at successive recall increments. Top-decile capture is the number of positives in the highest-ranked ceil(0.10 × N) cells divided by all positives. Precision at that cut uses the size of the top decile. Stable cell ID breaks ranking ties. Zero-positive cohorts have undefined metrics. Optional AP intervals resample complete spatial blocks with enough support and two-class resamples. These intervals do not account for all dependence across adjacent blocks or uncertainty from having one test interval.

The release produces `heat_backtest.csv` with full and strict geography ranks, `heat_metrics.json`, a precision-recall PNG, observed/ranked GeoJSON, and a checksummed manifest. Audited examples use the fixed top-decile cut, including a captured emergence, a high-ranked false positive and the lowest-ranked missed emergence, when present. Outputs distinguish start eligibility, evaluability, and relative susceptibility scores. Probabilities remain uncalibrated.

## Verification

The synthetic CLI test used 30 cells, with 20 eligible at the 2020 cutoff and 19 evaluable in 2025. One cell with missing 2025 coverage retained both model scores and had no outcome or rank. The fixture moved the entire outcome packet away during training, checked that freeze output hashes stayed unchanged after evaluation, and verified that both baselines and both models used the same 19-cell cohort. The rank unit test gave AP (0.5 + 2/3)/2 = 7/12 and top-decile capture 1/2 with ties broken by cell ID. The other tests reject future provenance, wrong release and spatial leakage, and exercise missing classes and fold-local fitting. All example values describe generated inputs. The real CLI wrote `/private/tmp/gis-f09-real-status/heat_metrics.json` with `missing_thermal_hotspot_release`. F10 remains scientifically gated on independently validated classification transitions.

The final suite passed 168 Python tests, including five new F09 tests, and one Node test file. There were no failures or skips. Python reported 17 warnings from existing projection and hotspot libraries. Fixture outputs are under `/private/tmp/gis-heat-verified/test_full_cli_freezes_scores_a0/`.
