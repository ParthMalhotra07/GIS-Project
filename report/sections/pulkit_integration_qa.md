# Pulkit consumer integration and downstream QA

The corrective branch starts at verified origin/main `68c989accdcc0de7fe2db10d9cc478ba6ae59079`. The existing analysis outputs remain archived. This report distinguishes recreated checks on tracked evidence from corrected analyses that require the harmonized producer delivery.

## Audit and evidence status

| Conclusion or artifact | Status | Evidence |
|---|---|---|
| Canonical cell membership and eligible counts | Validated | `results/integrated_qa/v1/canonical_lattice.csv`; regenerated from the documented inverse-projected pixel-centre rule. Full 112 × 110 lattice, 12,211 cells with at least one eligible pixel, 109 empty cells, 1,202,707 eligible pixels. `r000_c022` has four eligible pixels. |
| Legacy boundary denominator discrepancy | Validated | `results/integrated_qa/v1/denominator_differences.csv`; each of the five archived Navya tables sums to 1,202,711 pixels and differs in 46 cells. The discrepancy is four pixels net and is distributed across boundary cells. |
| Archived classification signals | Experimental | `results/integrated_qa/v1/archived_temporal_flags.csv`; legacy aligned_v4 mapped class disappearances and net built-up loss. |
| Definitive LULC transitions | Blocked | Pending Parth's dated independent-reference evidence for each reported period and the exact harmonized input release. |
| Corrected annual, common-support and hotspot outputs | Blocked | New Dayal/Parth release references and matching thermal delivery are unavailable. The initial real command stopped at the missing `GIS_DATA_DIR/shared-release/consumer_manifest.json`. |
| 2025 archived index extrema | Validated as a transcription of producer diagnostics | `results/integrated_qa/v1/archived_index_extrema.csv` records NDVI maximum 1.28487884998 and NDWI minimum −1.17100274563 from Navya's archived `validation_final.json`. Cause remains not evaluated. |
| Thermal regression | Experimental spatial association | `results/integrated_qa/v1/thermal_regression_diagnostics.csv`, derived from `results/thermal/regression.csv`. |
| New uncertainty intervals | Not evaluated | No independent cell intervals or pixel-level significance were added. |

Cross-checking the canonical lattice against older annual summaries does not provide the original valid-pixel membership. Replacing denominators alone would combine different footprints. The corrected workflow recomputes annual class, thermal and index support from the original masks. It computes class fractions on annually valid class pixels and matched temperature contrasts on the shared class and thermal support at both dates.

## Interpretation

The archived 2020→2025 mapped built-up loss is 450,708 pixels net on 1,202,704 common valid pixels, or 0.3747456 of that footprint. The archived water count drops from 12,226 to zero on the same pair's class-valid support. Those are review signals from `phase2-final-v1` using aligned_v4, pending independent check. Landsat-derived training or validation labels provide development evidence. The software does not mutate pixels when a rule triggers.

On the archived five regressions, the maximum absolute predictor correlation ranges from 0.899 to 0.931, design condition numbers range from 77.31 to 99.49, and residual Moran's I ranges from 0.652 to 0.710. Correlated predictors make individual OLS coefficients sensitive to predictor inclusion and sampling. Positive residual spatial dependence limits ordinary independent-error inference. Interpret the fitted coefficients as spatially dependent associations subject to confounding and measurement limitations. Any future uncertainty analysis needs dependence-aware geographic blocks and suitable separation by observation period. The 30 m output spacing does not establish independent 30 m thermal measurements.

For a normalized difference, negatives after the Collection 2 scale and offset and a near-zero operand sum can yield values outside [−1,1]. Masks or different compositing order can also change the result. The archived extrema do not locate the exact pixels or recover their input reflectance. The portable runner records raw index values, paired scaled reflectance, independent masks, counts, sums, reconstructed ratios and disagreement indicators at flagged pixels. Diagnostic thresholds are |sum| ≤ 0.01 and raw-versus-stack ratio disagreement ≥ 0.001. A comparison uses the harmonized stack for the same sensor scenario. The archived Dayal and Navya inputs used different acquisition windows or sensors, so they cannot be combined to attribute the legacy excursions. Values remain unchanged.

## Reproduction and handoff

PowerShell, using the new consumer requirements. A directory passed to either command must be new.

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -m pip install -r analysis/change/requirements-consumer.txt
python -m pytest -q tests/change/test_integration_qa.py
python -m analysis.change.integration_qa archived --output results/integrated_qa/v1-reproduced
python -m analysis.change.integration_qa run --manifest GIS_DATA_DIR/shared-release/consumer_manifest.json --output results/integrated_qa/harmonized-v2
```

The tracked archived run used the `archived` command with `--output results/integrated_qa/v1`. See its `status.json` for exact source checksums and fixed thresholds. The prospective corrected command accepts portable NPZ arrays, or Earth Engine Python API transport with `--ee-project <approved-project>` and existing Python API credentials. It does not require rasterio or earthengine.exe.

The new, corrected run writes `canonical_lattice.csv`, `annual_cells.csv`, `matched_period_cells.csv`, `transitions.csv`, `temporal_flags.csv`, `thermal_pixel_flags.csv`, `scale_sensitivity.csv`, `hotspot_{300,600}m_b{999,4999}_primary.csv`, matching `persistence_*.csv`, 2025 L8-only/L9-only hotspot and persistence rows at B=999 on both scales, and `status.json` with the input and output hashes and scene records. The historic 50% LST cutoff applies regardless of scale or sensor. Joint-period tabulations retain fixed 50%/80%/90% sensitivity labels with 80% primary. Primary 2025 uses L8+L9. The year-specific sensor runs, classes and Celsius conversion are validated before inference.

### Consumer adapter contract

Dayal, Parth and Navya can provide a normalized consumer manifest without editing their own producer code. Set `schema_version: 1`, `is_fixture: false`, `release_id`, `grid_id`, `aoi_version`, `crs`, `dimensions` as [width,height], `affine` in Earth Engine order, and `products`. Optional `canonical_lattice` has a relative `path` and `sha256`; its CSV has all `cell_id` and `eligible_pixels` values. Consumers recompute the rule either way and require an exact match if the table is provided.

Each `products` record repeats the release identity and declares `year`, `variant` (primary, l8_only, l9_only), `product` (stack, qa, lulc, env), `version`, `asset_id`, `producer_manifest` and `producer_manifest_sha256`. The producer CSV or JSON must uniquely contain the matching year/product/variant/asset/version/grid keys. Non-stack entries also declare `source_stack_asset`. Declare `bands`, `units`, `dtype`, `nodata`, `validity: per_band_binary_mask`, the canonical `window`, `collection: Collection 2 Level 2`, actual `scenes` as id/sensor/date objects, `scene_count_by_sensor` and `sensor_processing` with the optical and thermal bands, QA exclusions, water preservation and scale/offset pairs. The exact data band and sensor contracts are in `analysis/change/consumer_release.py`. Class maps also declare `class_codes`. For local transport, provide `npz` and `sha256`, with one array per value band and a Boolean or uint8 `mask_<band>` array. For EE transport, the asset properties must bind the exact product year, variant, version, grid and release. No credentials or private array sources belong in Git.

Parth's optional `--approval` JSON binds `release_id` and `manifest_sha256`, and lists period decisions with `start_year`, `end_year`, `status`, `dated_reference_evidence` and `approval_record`. Definitive transition status requires approved evidence for all reported periods. Pulkit owns reruns and downstream reconciliation once the adapter is available. At audit time origin showed older Dayal and Navya branches, but neither of the named corrective producer branches was published.

The archived audit command was also smoke-tested with all rasterio imports explicitly forbidden. The full legacy regression suite used the existing local scientific environment, which provides the original GeoTIFF dependencies. Windows itself and the authenticated Earth Engine download were not exercised here.

Verification on this branch: 141 Python tests passed in the legacy plus corrective suites, including 11 corrective tests. All 11 corrective tests also passed with rasterio imports forbidden. The Node preprocessing test passed. The synthetic full run exercises both scales, the historic permutation settings, sensor alternatives, raw ratio preservation, source disagreement, missing or duplicate denominators, and post-validation archival output. The small synthetic hotspot grids can produce undefined local variance, which remains explicitly untested via the existing inference code.

## Producer intake recheck

The intake inventory at `results/integrated_qa/v1/producer-intake-v7.json` was regenerated with:

```powershell
python -m analysis.change.producer_intake --output results/integrated_qa/v1/producer-intake-v7-reproduced.json
```

Fetch the producer branches first so the pinned Git objects are available. The command cross-checks Parth's v7 index, detailed manifest and producer reopen evidence, Dayal's v2 retained-cell eligibility table and scene lists, and Navya's published manifest. The seven v7 asset IDs and all annual valid class counts reconcile against the 1,202,707 AOI-centre denominator. The 12,211 retained cell counts exactly match Dayal's published table. Scene IDs and acquisition dates agree for all seven slots. Parth's v7 rows still cite `final/v1/stack_YYYY` under shared-grid provenance, while Dayal's current stacks are under `final/shared_contract_v2/{variant}/`. The join requires a producer attestation of input equivalence or a corrected producer delivery. Comparable scenes alone do not establish identical composites, masks or provenance.

Navya's available manifest still gives five earlier `thermal/final/v1/env_YYYY` assets. The seven corresponding v2 environmental slots, including both 2025 single-sensor products, are unconfirmed or absent. This reviewer lacks authenticated Earth Engine access. The generated JSON is a blocked intake inventory, not a harmonized input manifest or corrected raster analysis. Independent accuracy remains blocked. The consumer now accepts the v2 QA `eligible` band and the producer's retained-only count CSV via `domain: eligible_only` and `count_field: eligible_pixel_count`. Any pixel membership mismatch fails validation. The consumer binds Parth's `producer_release_id: lulc_v7` separately from the identity of the eventual composite bundle.
