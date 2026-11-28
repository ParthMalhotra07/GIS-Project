# Phase 2 validation and release record

Implemented by **Dayal Gupta**, taking over **Pulkit Pandey's** assigned GIS
implementation. Existing authorship is retained. This record concerns real
mapped transitions and explicitly separate synthetic tests.

## Baseline and Phase 1 checks

Started from `codex/dayal-pulkit-phase1-grid` at baseline commit
`4eaf646388b9dde041b6122fa676e2cb38917ab6`. Phase 1 code/results/tests were
uncommitted; their byte hashes and producer-file hashes were recorded in
[`preflight.json`](preflight.json) before Phase 2 changes. Created branch
`codex/dayal-pulkit-phase2-transitions` at the same HEAD without moving files.
No applicable AGENTS.md was found in the repository or ancestor directories.
Remote heads were read and main matched this baseline; existing work was not
reset, cleaned, merged, pushed, published or tagged.

Phase 1's GeoPackage and source configurations matched their recorded SHA256
values. Reopening/revalidation independently confirmed 12,211 unique cells,
valid geometries, zero area overlap and exact partitioning of 1,202,707 eligible
pixel centres. Team/consumer acceptance and the 46-per-year Navya boundary
differences remain pending; they do not gate these full-pixel LULC transitions.
The only inherited file updated is `analysis/change/README.md`, by appending
the requested Phase 2 documentation. Original README bytes remain intact.

The shared guide, root README, configs, Parth manifest, Phase 1 code/records,
producer interfaces and Parth's actual metrics/report were consulted. The
referenced Pulkit plan/source-links ZIP is still absent: only request text was
attached. No embedded prompt or missing reference content was treated as a
separate instruction or invented.

## Verified real LULC inputs

Selected exactly five manifest rows with `(lulc,year,final,aligned_v4)`.
All five original EE assets were reopened under Dayal's existing credentials:
`projects/gis-landcover-bengaluru-515517/assets/final/aligned_v4/lulc_YYYY`.
Native metadata matches EPSG:32643, EE affine
`[30,0,776640,0,-30,1433340]`, 1100×1120 and bounds
`[776640,1399740,809640,1433340]`.

The manifest has no local relative paths for these maps, and Drive TIFFs were
not available locally. Authorized read-only EE downloads created consumer
GeoTIFFs at:

`GIS_DATA_DIR/consumers/pulkit/lulc/aligned_v4/lulc_YYYY.tif`.

`GIS_DATA_DIR` was unset in this environment, so the repository-local fallback
was used. Each file has a `.source.json` binding its source URI, full manifest
row/hash, metadata and file hash. The transfer reuses the existing Dayal
download helper in 250-row strips. Its requests specify the exact native
transform and dimensions. Byte classes are safely transported with a separate
binary `source_mask` band; source masks are written as internal TIFF masks,
nodata is set to 0, and zero is excluded independently of mask values.

All five local rasters reopened as a single Byte `class_id` band, nodata 0,
with exact affine/bounds/dimensions and valid unmasked codes. Complete-window
scans reject invalid/noninteger/unmasked codes and honour masks. A first
download attempt failed before publishing a consumer copy because macOS Python
had no CA bundle configured for urllib. The consumer wrapper uses the installed
certifi bundle; TLS verification was never disabled. No producer code or
manifest was changed to address this environment issue.

Additional **fresh** EE checks compared complete-domain class and mask histograms
and native-grid sampled pixels with each local copy. All five matched. See
[`source_transfer_validation.json`](source_transfer_validation.json). These
checks verify the transfer; they are not independent classification accuracy.
The EE products expose code 0 under nonzero masks, so mask-only validity would
be wrong. Their manifest commit `c192b14` and year/scope/version are recorded as
producer declarations selected through the asset URI. The assets' metadata
contains no independent source-season/execution record. This limitation remains
explicit; published Drive TIFF encoding is separately untested.

## Real pilot before the full study

Actual pilot command:

```bash
.venv/bin/python -m analysis.change.transitions run --lulc-version aligned_v4 --mode pilot --run-id phase2-pilot-v1 --output results/change/phase2/pilot/v1 --download-ee
.venv/bin/python -m analysis.change.check_transition_pilot --output results/change/phase2/pilot/v1
```

No separate pilot LULC export was substituted. The window uses global row 100,
column 300, 500 rows × 400 columns of the verified final maps. All 200,000
centres are eligible and pair-valid; 199,997 are valid across all five years.

An independent Python Counter, inverse-WGS84 centre calculation and direct
per-class counts matched all 16 transitions and all common-footprint class areas.
The check also records actual start/end classes, masks and pair validity in an
8×12 subwindow at global row 100/column 300, plus one explicit global sample
for every observed transition combination. Pixel area was independently
verified as 900 m². The pilot output and machine evidence are in
[`pilot/v1/pilot_independent_check.json`](pilot/v1/pilot_independent_check.json).
This passed **before** the full-study command ran. No visual confirmation or
teammate review is claimed.

## Five real comparisons and common footprint

Actual full-study and revalidation commands:

```bash
.venv/bin/python -m analysis.change.transitions run --lulc-version aligned_v4 --mode all --run-id phase2-final-v1 --output results/change/phase2/final/v1
.venv/bin/python -m analysis.change.transitions validate --output results/change/phase2/final/v1
.venv/bin/python -m analysis.change.check_lulc_transfer --run results/change/phase2/final/v1 --output results/change/phase2/source_transfer_validation.json
```

All five comparisons have status `ok`, were reopened from disk and reconciled.
The accepted eligible denominator is **1,202,707 pixels / 1082.4363 km²**.

| Pair | Pair-valid pixels | Valid area km² | Excluded pixels | Pair-valid fraction |
|---|---:|---:|---:|---:|
| 2005→2010 | 1,202,702 | 1082.4318 | 5 | 0.9999958427114833 |
| 2010→2015 | 1,202,702 | 1082.4318 | 5 | 0.9999958427114833 |
| 2015→2020 | 1,202,707 | 1082.4363 | 0 | 1.0 |
| 2020→2025 | 1,202,704 | 1082.4336 | 3 | 0.99999750562689 |
| 2005→2025 | 1,202,704 | 1082.4336 | 3 | 0.99999750562689 |

All-years-common footprint: **1,202,699 pixels / 1082.4291 km²**, fraction
**0.9999933483383734**. Eight eligible centres are missing in one or more years.
All five common-year class totals use exactly this denominator. Pairwise start/
end marginal areas remain explicitly distinguished from this trend.

Each comparison passed:

- Sum of all 16 integer counts equals independently accumulated pair-valid count.
- Row/column totals equal directly counted starting/ending class marginals.
- Sum of transition areas equals valid comparison area (absolute tolerance 1e-9 km²).
- Gross built-up gain minus loss equals ending minus starting built-up count.
- Diagonal plus off-diagonal mapped counts partition valid observations.

Counts are primary; full-pixel area comes from the projected affine determinant,
not an assumed CRS/scale string or clipped polygon area. Every 16-entry matrix
includes zero combinations in fixed start/end order [1,2,3,4]. Missing pixels
are excluded rather than unchanged. No 50% 300 m cell filter was applied.

Output [`final/v1/`](final/v1/run.json) contains 80 transition rows, 60 class-area
rows (40 pairwise and 20 common), five built-up rows, five coverage rows and five
validation rows. All CSVs and input audit are hash-bound in `run.json`. The
whole run directory is made visible atomically only after staged files reopen
and reconcile. Existing versioned results are never replaced.

The run records exact input references and hashes, source versions, grid/AOI,
configuration hashes, masks, commands, software and analysis windows. The
producing implementation is still **uncommitted**: `producing_code_commit=null`
is explicit, baseline HEAD is labelled as the baseline, and exact source
snapshots/hashes are included. No commit, external access check or team approval
is fabricated. The source-transfer checker was added after generating the
analysis and is separate corroborating evidence; generating-code snapshots
remain unchanged.

## Synthetic tests and existing regressions

```bash
.venv/bin/python -m pytest tests/change/test_transitions.py -q
MPLCONFIGDIR=/private/tmp/gis-phase2-mpl .venv/bin/python -m pytest tests gee/thermal/tests -q
node tests/prep/test_build_stack.cjs
```

**16 focused Phase 2 tests passed. 107 total Python tests passed**, including
Phase 1, preprocessing, classification/label and thermal regressions. Both
existing JavaScript fixture groups passed. Logs:
[`tests_python.txt`](tests_python.txt), [`tests_javascript.txt`](tests_javascript.txt).

Synthetic cases cover the independent 2→1 toy and three unchanged observations,
all 16 combinations, nodata in either year, independent raster/numpy masks,
unknown/noninteger/nonfinite exposed values, affine mismatch, pair-valid but
common-invalid observations, simultaneous gain/loss, zero starting built-up,
empty valid comparisons, area/units rejection, window/direct agreement and
changed output detection. They are labelled synthetic and do not substitute
for the real pilot or any full-study comparison. Assertions were not weakened.

## Interpretation and completion

The large mapped built-up losses (including -444.7773 km² for 2005→2025 on its
pairwise footprint) require Parth's review. Reconciliation proves arithmetic,
not that the mapped trajectory is real. Published RF test OA spans 0.70–0.90
with only 20 test observations per year. Agriculture/barren and water have
0–2 test observations per class/year; vegetation PA in 2020 is 0.1667 and
built-up PA in 2025 is 0.5714. Spectrally derived labels are not independent
external validation. No error correction, confidence interval or causal claim
is made. See [`report/sections/pulkit.md`](../../../report/sections/pulkit.md)
for methods, observed results and specific limitations.

**Phase 2 technical success condition is met:** all five real comparisons and
common-footprint summaries were generated, reopened and reconciled. Parth review,
independent consumer access, team acceptance and exact source-season/execution
provenance remain pending. Missing Pulkit reference documents remain a reference
gap. Hotspots, persistence, Heat Explorer and final report assembly were not
implemented. Handoff is prepared in
[`analysis/change/phase2_handoff.md`](../../../analysis/change/phase2_handoff.md);
no external message, publication, merge or release was performed.
