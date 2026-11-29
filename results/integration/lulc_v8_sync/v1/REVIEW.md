# LULC v8 integration review

Reviewed main: `40d1eb94aa1ccfec93dcee13e85c81278ab0468c`.
Original producer branch: `f37ebccf68d6bf8f18f3678709f7fd384875a6be`.
Synced implementation: `d693e02` (main merged into feature only; no conflicts).

## Result and scientific gate

The release code and audit are ready for integration review. This is technical
validation of the release contract, not independent map accuracy. Independent
accuracy remains **blocked/not evaluated**: labels are spectral-derived
training/development data. Held-out development OA remains 45%, 70%, 80%,
65%, 60%; these values do not establish real-world transition accuracy.

The observed v8 maps retain the reported 2020–2025 built-up decline from
1,031,066 to 90,396 pixels and water decline from 8,976 to zero. These remain
unreviewed anomalies with insufficient independent dated evidence. No map,
label, unusual value, class count, or anomaly flag was corrected by this sync.
The old report's baseline paragraph about April 1 describes the historical
pre-v2 configuration, not the current synchronized contract. Current main
and the validated v2 adapter use January 1 inclusive–May 1 exclusive.

## Source and runtime review

- The confirmed AOI, grid and class config are byte-identical to main.
- Source code validates the frozen grid, window, sensor/year assignments,
  seven scene inventories, shared mask/scaling rules and versioned exports.
- Runtime initialization/export remains explicit; this review submitted no
  export tasks and retrained no classifiers.
- Read-only reopening passed for all seven v8 assets: metadata/provenance,
  exact EPSG:32643 affine/dimensions, class histograms and sampled values.
  Each asset's valid class support matches the corresponding shared v2
  optical QA support pixel-for-pixel (zero mask disagreements).
- The 210 producer label/manifest/release files remain byte-identical to the
  original branch. `static_review.json` and `ee_review.json` hold evidence.
- Drive copies were not freshly reopened by this review. The producer's
  original Drive GeoTIFF verification is preserved, not relabelled as new QA.

## Explicit deletion review

Commit `ea13e23` intentionally grouped ten public-file deletions under local
planning/backup/automation cleanup. That cleanup is outside this LULC release.
All ten files and main's `.gitignore` were restored byte-for-byte; the final
PR deletes none of them.

`labels/sites_backup.csv` is a historical spectral-derived label backup,
not an independent reference dataset. Keeping it does not promote its labels
to validation truth. Active training/label paths remain unchanged.

`run_automation.py` is a historical one-shot runner. It includes an automatic
`git push origin main` path; it was inspected but never executed here. Keeping
main's public file avoids bundling its deletion with the release. Use the
explicit versioned LULC commands for this integration; any retirement/hardening
of that old runner should be a separately reviewed change.

## Checks

Actual local checks on the synchronized tree:

- `python -m pytest -q tests/lulc tests/test_compare.py tests/test_prepare_labels.py`: **50 passed**.
- `python -m pytest -q tests gee/thermal/tests`: **230 passed**, 62 existing warnings.
- `node --test tests/prep/test_build_stack.cjs`: **passed**.
- Original v8 verification function `_validate_asset` run read-only for all
  seven published assets, plus direct comparisons with shared `n_opt` masks:
  **passed, zero mask disagreements**. No Drive/EE exports were generated.

## Thermal prerequisite and next integration

PR #7 currently references `lulc_v8`, code commit
`4c0674800e4419725ca8f819c0e81505954f8ff3`, and the exact five primary v8 asset
IDs. Its Dayal source stacks and producing commit `af31de4...` match the v8
manifest. These static references were checked; #7 still needs its base/CI
rechecked after the LULC PR is merged.

The thermal release ID is
`navya_thermal_stats_v2_shared_contract_v2_lulc_v8`; the shared source release
is `shared_contract_v2`. Pulkit should consume those exact releases after both
PRs merge and rerun integration QA on common validity support. The new thermal
statistics' corrected denominators do not independently validate the classes.
Do not present the anomalous class changes as established real-world changes.
