# GIS upgrade handoff

Code was implemented against main at `68c989accdcc0de7fe2db10d9cc478ba6ae59079`. The backend and local presentation workflow can run against labelled fixtures. No new real Bengaluru temperature effects, forecast skill, facility ranks or intervention shortlists have been published.

| Item | Code and release status | Evidence needed for real analysis |
|---|---|---|
| M0 / G00 | [Audit](repository_audit.md), [shared schema and QA](foundation_and_qa.md). Fixture-tested, real pilot blocked. | Dayal, Parth and Navya to transfer the archived, checksummed class and Celsius TIFFs and related mask evidence in the [pilot config](../../config/upgrade_pilot.json). |
| F01 | Screening, independent audit ingestion, class/transition confusion matrices and per-period decision output. | Parth and independent reviewers to approve criteria before reading dated reference outcomes, collect class and transition samples, and record provenance. |
| F02 | [Population exposure](population_exposure.md), with real JRC population input prepared and numerical conservation checked. | Navya to review a G00 2020 thermal release. |
| F03 | Matched LST comparisons, strict sensitivity and a map. Fixture-tested. | Validated classification for the selected period, same-pixel thermal/LULC support and comparable thermal acquisition review. |
| F04 | [Facility buffers](facility_exposure.md). Fixture-tested. | Pulkit to supply a dated facility snapshot. Public Overpass requests failed. Navya to review thermal and hotspot inputs. |
| F05 | [Budget optimization](intervention_prioritization.md). Fixture-tested. | Reviewed F02, five validated hotspot epochs and suitability/resource records. |
| F06 | [Cooling-distance profiles](cooling_distance.md). Real WorldCover tree candidates prepared. | Navya to review thermal and dated site geometry and obtain confirmed lake identities. |
| F07 / F08 | Local explorer and shared evidence queries. Fixture mode is opt-in. The assistant uses deterministic templates. | Supply the exact reviewed G00 and any reviewed feature manifests to enable real layers. |
| F09 | [Thermal backtest](emerging_hotspot_backtest.md). Fixture-tested. | Obtain five archived Celsius sources and review their common hotspot protocol. |
| F10 | [Growth backtest](urban_expansion_backtest.md). Fixture-tested. | Obtain 2015, 2020 and 2025 aligned_v4 TIFFs and independently validate both periods. |
| F11 | Bounded scenario modelling and held-out checks. Fixture-tested. | Independently reviewed classification, aligned LST, static elevation and a dated eligible substrate inventory. Real execution additionally needs adequate held-out support and skill. |

## New real-data commands

F01 independent review works on a release-bound audit CSV. Use one row per audited sample and period. The fields are `release_id`, `grid_id`, `is_fixture`, `cell_id`, `sample_id`, `period_start`, `period_end`, `review_status`, `source_id`, `reviewer`, `stratum`, `independent`, `start_observation_date`, `end_observation_date`, `reference_start_class`, `reference_end_class`, `mapped_start_class` and `mapped_end_class`. Resolved independent records enter the metrics. Ambiguous, insufficient, or discrepant records identify excluded cells for downstream analyses. Sampling probabilities can be preserved in the input. The software reports sample metrics without area adjustment and assumes the reviewer attests independence. Criteria JSON binds the exact `input_manifest_sha256`, lists `periods`, `approver`, `preapproved_criteria`, `sampling_design`, `independent_reference_protocol`, `min_reference_per_class`, `min_transition_samples`, `min_changed_and_stable_samples`, `min_producer_accuracy`, `min_user_accuracy` and `min_transition_agreement`. Stage a separate approval record scoped to the intended periods if that period set differs between features.

```sh
python -m analysis.upgrade review-classification --release results/upgrade/upgrade-pilot-v1 \
  --audit /path/to/independent_reference_audit.csv --criteria /path/to/preapproved_criteria.json \
  --output results/upgrade/f01-reference-v1

python -m analysis.upgrade run-matched --release results/upgrade/upgrade-pilot-v1 \
  --config config/upgrade_matched_heat.json --review results/upgrade/f01-reference-v1/f01_review_manifest.json \
  --thermal-review /path/to/thermal_period_review.json --output results/upgrade/matched-v1

python -m analysis.upgrade run-scenarios --release results/upgrade/upgrade-pilot-v1 \
  --config config/upgrade_cooling_scenarios.json --review results/upgrade/f01-reference-v1/f01_review_manifest.json \
  --thermal-review /path/to/thermal_period_review.json --auxiliary /path/to/ancillary_manifest.json \
  --output results/upgrade/scenarios-v1
```

The thermal review binds `input_manifest_sha256` and the selected `period` and supplies `validation_status: validated`, a `reviewer` and `evidence`. F03 uses 1:1 matching without replacement. Converted cells and stable vegetation references are classified from pixel cross-tabs on both dates, and matched by starting vegetation/LST calipers and a projected distance limit. The stricter configuration is versioned. Candidate coverage exclusions and unmatched rows remain in the CSV. Pair differences, IQR and balance are descriptive because the pairs may share spatial dependence. The unit example gives +4 °C from a +5 °C converted cell and +1 °C reference. These are fixture values.

F11 uses newly built G00 annual fields `lulc_lst_*` for each year's shared LULC/LST pixel support. Older releases need rebuilding for those fields. The auxiliary manifest must have the G00 identity and `input_manifest_sha256`, `source_id`, `version`, relative `path`, CSV `sha256`, `eligible_land_year`, `validation_status`, `reviewer` and `evidence`. Its CSV uses the release row identity, `cell_id`, `elevation_m` and `eligible_agri_barren_frac`. A baseline-season linear model omits agriculture/barren from its composition regressors and holds elevation fixed. It is screened against a constant-LST baseline at held-out locations in both seasons, with MAE, RMSE, bias and residual Moran's I where defined. Ridge results describe sensitivity to model specification. Scenarios require enough evidenced substrate, conserved fractions, and both marginal and multivariate training support. The result is a conditional modelled surface-temperature difference. It does not estimate causal cooling or confirm planting feasibility. A known synthetic model gives −1 °C for a supported +10 percentage-point substitution and zero for no substitution.

## Local review and demo

```sh
python -m dashboard --release /path/to/g00-release \
  --feature F03=/path/to/matched-output --feature F10=/path/to/growth-output
```

Open the printed loopback URL. To use synthetic data, explicitly add `--allow-fixture`. The app shows its fixture banner. For real G00 marked `not_evaluated`, attach a review via `--review`, with `input_manifest_sha256`, `validation_status: validated`, `reviewer` and `evidence`. To approve an exact feature export for display, include its manifest checksum under `approved_feature_manifests` keyed by feature ID. Data from different G00 releases cannot be combined. The app verifies source file checksums and row identities before showing a layer. Deployment and any optional hosted model provider were left out of the local workflow.

Pick two dates using a common LST scale, then select a cell to inspect annual coverage and common-support change. Ask about mapped land-cover history, a matched temperature contrast or a growth score. The answer includes uncertainty wording and a reference to the exact table, fields, coverage and cell IDs. In the analytical results panel use feature, scenario and budget filters. Use the two map selectors to compare observed outcomes and frozen scores, or temperature rank and exposure rank, when suitable outputs are attached. Finish by inspecting the current blockers and showing how an unavailable result stays out of the maps. Fixture results show the software behavior and cannot support Bengaluru findings.

## Verification and real blockers

The real F03 status is in `/private/tmp/gis-f03-real-status/matched_heat_summary.json`. F11 status is in `/private/tmp/gis-f11-real-status/cooling_model_metrics.json`. Both runs stopped before analysis because the joint analytical release is absent. The absent rasters, authentic independent reference interpretations, dated facility/site inputs and team scientific reviews are external to the repository. They cannot be replaced by generated values.

### Verified local fixture

A labelled demo release and its matching F03 export are in the ignored workspace directory `GIS_DATA_DIR/upgrade/demo-fixture/`. The matched synthetic cell `r000_c000` has a +1 °C recorded contrast. Start the local explorer with:

```sh
python -m dashboard --allow-fixture \
  --release GIS_DATA_DIR/upgrade/demo-fixture/fixture-release \
  --feature F03=GIS_DATA_DIR/upgrade/demo-fixture/fixture-matched
```

The full Python suite passed 177 tests with no failures or skips. The final matched CLI fixture was independently rerun after adding a known +1 °C demo pair. The JavaScript preprocessing test passed, the dashboard client passed `node --check`, and three loopback HTTP requests returned 200. The read-only API, release identity checks and grounded fixture response were tested. Browser rendering and interaction were not tested in this environment. The dashboard remains local.
