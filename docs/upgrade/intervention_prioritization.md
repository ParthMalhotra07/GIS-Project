# F05 green-infrastructure prioritisation

The screening and allocation engine is implemented and fixture-tested against audited base `68c989accdcc0de7fe2db10d9cc478ba6ae59079` on main. The real command recorded three blockers: the shared G00 release, F02 exposure release, and suitability/resource inventory are absent. The new code does not publish a real shortlist while those inputs are missing.

## Eligibility and objective

Each canonical cell must be eligible in the primary F02 2020 exposure table, have a definitive hotspot label from each of the five study years, and carry independent vegetation and water observations covering at least 80% of the cell. Any mapped water on valid support, or an explicit unsuitability flag, excludes the cell. Each candidate also needs a traceable suitability evidence ID and a positive integer resource requirement. The source package declares the meaning and derivation of resource units. Unit costs are scenario assumptions, and the program does not estimate expenses, tree counts or planting space.

The primary utility is a fixed weighted sum of three values: F02 exposure divided by the maximum over eligible candidates, the fraction of five annual observations with a hotspot flag, and one minus the vegetation fraction. If all eligible exposure values are zero, the normalized exposure component is zero. Primary weights are 4/9, 2.5/9 and 2.5/9, based on the plan's three-component version without a facility term. A separate vegetation-weighted scenario uses 0.35, 0.25 and 0.40. Both use the same cohort and exposure normalization. Weights and budgets of 10, 25 and 50 resource units are versioned scenario assumptions chosen for testing the workflow. An independent suitability review is required for a real release.

The solver uses exact integer dynamic programming for 0–1 knapsack. It maximizes utility rounded to millionths, then minimizes total resource use, then prefers the earlier stable cell ID at the first differing selection. It compares hottest-first, most-populated-first, exposure-first, utility-first and seeded random even when F04 is unavailable. All baselines consider the same candidates, skip unaffordable cells and obey the same budget. With equal costs, sorting by utility reaches the same objective as the solver. The minimum-spend tie rule can leave zero-utility cells unselected. This additive objective measures the specified screening utility. It has no spatial beneficiary or cooling model.

## Inputs, commands and outputs

The suitability manifest is a JSON object containing `release_id`, `grid_id`, `is_fixture`, `source_id`, `version`, `observation_date`, `resource_unit`, `resource_method`, `path` to its relative CSV, and `sha256` of the CSV. The CSV contains at most one row per canonical cell and carries the same identity fields with `cell_id`, `vegetation_frac`, `vegetation_valid_frac`, `water_frac`, `water_valid_frac`, `excluded` (True or False), `excluded_reason`, `evidence_id`, and `resource_units`. Blank or absent observations are reported as exclusion reasons. Suitability evidence must independently support the classification inputs or come from a trusted external land and vegetation source. Scenario costs need a documented basis suitable for field-assessment screening.

```sh
python -m analysis.upgrade run-optimization \
  --release results/upgrade/upgrade-pilot-v1 \
  --exposure results/upgrade/exposure-pilot-v1 \
  --suitability-manifest GIS_DATA_DIR/upgrade/suitability/suitability_manifest.json \
  --review /path/to/f05-input-review.json \
  --config config/upgrade_optimization.json \
  --output results/upgrade/optimization-v1
```

The real review JSON must bind `exposure_manifest_sha256` and `suitability_manifest_sha256`, with `validation_status` equal to `validated`, `reviewer` and `evidence`. The parent release must include all five compatible annual hotspot labels to provide the persistence component. The five-epoch requirement applies to hotspot history and does not change F02's pairing of 2020 heat with 2020 population. Pulkit owns the exposure input and resource assumptions. The study team needs to approve the independent suitability and hotspot evidence.

The outputs are `intervention_candidates.csv` with components and exclusions, `intervention_allocations.csv` with per-strategy selections, `optimization_metrics.json` with objective and resource comparisons, `intervention_screening.geojson` with locations selected by any optimal run, and a checksummed manifest. The site evidence cites the suitability source and proposes checking planting space, access, ownership and utilities. Site feasibility remains unverified.

## Verification and results

The solver matched brute-force tests for 12 generated seven-cell data sets at five budgets. The manual fixture uses a budget of six units. Hottest-first takes the cell costing four units with utility 0.9. The exact solution chooses two three-unit cells with utilities 0.7 and 0.6 for total utility 1.3. A uniform-cost version ties utility-first at 1.6. The CLI fixture joined three cells, excluded one mapped water cell and verified that the budget-10 primary run selected only `r000_c000` at a cost of seven units. All values here describe synthetic fixtures.

The real command wrote `/private/tmp/gis-f05-real-status/optimization_metrics.json` with `missing_g00_release`, `missing_f02_exposure_release` and `missing_suitability_and_resource_inventory`. F06 can proceed independently once reliable thermal data and independently dated lake and green-space boundaries are available.

The final suite passed 158 Python tests, including 4 new F05 tests, and one Node test file. There were no failures or skips. The Python suite emitted 14 warnings from legacy projection and hotspot dependencies. The fixture artifact directory is `/private/tmp/gis-optimization-verified/test_optimization_cli_joins_g00/fixture-optimization/`.
