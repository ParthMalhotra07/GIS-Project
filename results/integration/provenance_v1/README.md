# Integration provenance cross-check — v1 (record level)

Prepared 2026-12-01 by Navya Sharma with AI assistance. This is an
AI-assisted technical check of repository records. It is not producer
sign-off, team acceptance or independent review. It complements issue #9;
it doesn't replace Pulkit's spatial QA. No Pulkit-owned module, archived
output, AOI, grid, class code or date window was changed.

Run: `python analysis/integration_provenance/check_lineage.py` (writes
`lineage_check.json`; add `--check` to only verify). Tests are in
`tests/test_integration_provenance_v1.py`.

## Result: pass (all record-level checks)

| Check | Result |
|---|---|
| Producing commits | shared_contract_v2 `af31de4`, LULC v8 `4c06748`, thermal stats v2 `5b7141b`. Consistent across manifests and thermal `inputs.csv`. |
| Variant inventory | Stack, QA and class all exist for 2005/2010/2015/2020 primary and 2025 primary, L8-only and L9-only (7 variants). Thermal v2 covers the 5 primary years only, as statistics. |
| Asset links | Thermal v2 inputs point to the exact shared-v2 stacks and v8 class assets. Every v8 row's source stack is the matching shared-v2 stack at `af31de4`. |
| Scene lineage | v8 scene IDs equal the shared-v2 scene inventory for all 7 variants, and the thermal v2 scene counts agree. |
| Fixed window | 1 January inclusive to 1 May exclusive in every source, and every scene date lies inside it. |
| 2010 April | Zero April 2010 scenes in v8 and in shared v2. The window was not widened. |
| Denominators | Thermal v2 reconciles 12,320 cells to 1,202,707 eligible centres with 0 per-cell mismatches. v8 class-valid support: 1,202,669 (2005), 1,202,673 (2010), 1,202,707 (2015/2020/2025 primary and L8-only), 1,202,692 (L9-only). The 2025 three-way common support is 1,202,692. |
| Coverage rules | The published thermal statistics keep the historic 50% rule. The new matched-period QA rule (80% primary, 50%/90% sensitivity) applies to issue #9's new spatial work. |

## Not verifiable from records here (needs access or another owner)

- **Spatial reconciliation on arrays, and new hotspot/persistence/reversal
  QA.** This needs Earth Engine read access and compatible class/QA arrays;
  it's issue #9, owned by Pulkit.
- **Environmental arrays for 2025 L8-only and L9-only.** Thermal v2 doesn't
  export them. New environmental spatial or sensor-sensitivity checks need
  arrays derived from the exact shared-v2 stacks, with separate masks.
- **Class-valid vs optical-QA agreement.** Recorded as zero disagreements by
  the v8 Earth Engine reopen review; not re-run here.

## PR #11 statements checked against records

- **Verified:** Phase 4 inputs are Parth `aligned_v4` plus Navya thermal
  `final/v1` (`results/change/phase4/release_inventory.json`).
- **Verified:** the v8 commit `4c06748` and thermal v2 commit `5b7141b`.
- **Verified:** thermal v2 outputs are statistics, not environmental arrays.
- **Not verifiable from manifests:** the stated Phase 4 window of 1 January to
  1 April (exclusive) for Dayal's stack/QA. `manifests/dayal.csv` has no
  window fields, so this rests on PR #11's account.

## Live text checked for staleness

- **`report/sections/pulkit_integration_qa.md` line 13 (Pulkit).** It says
  "New Dayal/Parth release references … are unavailable". shared_contract_v2
  (`af31de4`) and lulc_v8 (`4c06748`) are now merged on `main`, so that part
  is stale. The matching environmental arrays are still absent, so that part
  holds. **Not edited** (Pulkit-owned record); reported for him to update.
- **`docs/upgrade/completion_handoff.md` F10 and
  `config/upgrade_growth_inputs.json` (upgrade owners).** Both name LULC
  `aligned_v4`, which the v4→v8 chain superseded. The doc matches its pinned
  config, so this is a pinned-input decision rather than a stale sentence.
  **Not edited**: switching the backtest to v8 is an owner decision.
- **`README.md` "Integrated analysis and review package".** It doesn't say the
  Phase 4 package predates the current releases. A one-line status pointer is
  proposed in a separate branch (`navya/readme-current-status-v1`).
