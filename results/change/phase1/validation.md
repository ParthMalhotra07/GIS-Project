# Phase 1 validation — real inputs and separate synthetic checks

Implemented by Dayal Gupta on 2026-11-27 for Pulkit Pandey's assigned GIS
workstream. Started on clean `main` at
`4eaf646388b9dde041b6122fa676e2cb38917ab6`; implementation branch:
`codex/dayal-pulkit-phase1-grid`. No existing contributions were rewritten.
No applicable AGENTS.md was found in the repository or ancestor directories.
Remote branch heads were checked read-only; remote main matched this baseline,
and no Pulkit grid branch was present. Existing Dayal/Parth/Navya work and
validation records were inspected and reused. No reset, clean, push, merge,
release or external message was performed.

## Inputs and provenance

The shared project guide, root README, configurations, all three producer
manifests, preprocessing/classification/thermal interfaces and existing tests
and validation records were inspected before implementation. The request's
attachment directory contains only `Pasted text.txt`; Pulkit's referenced ZIP,
plan and source-links file were not available in it or found in the checked
repository/local reference locations. Their contents have not been invented.
No embedded start prompt was executed.

Grid/AOI numerical definitions are the unchanged Dayal-delivered contract.
`config/grid.json` still records no teammate approval; technical validation here
does not invent formal acceptance. The user's request authorizes using Dayal's
delivered full-study grid. [`cells.metadata.json`](../../../analysis/change/cells.metadata.json)
binds the exact configuration hashes, source origin, dimensions and AOI version
to the generated file.

`GIS_DATA_DIR` was unset; the documented fallback resolved to
`/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR`. All 14 local Dayal ready
TIFFs reopened with expected metadata, complete masks and values. Their bytes
matched existing producer SHA256 records and their year/version/producing
commits matched recorded producer runs. Full-study producing commit:
`a48154617422ed3832383608d9cc4c753b3574e9`. Pilot v2 producing commits:
2020 `87c1101fa9f95ca4727e604bd8530c54e0e77a0f`,
2015 `3aeee998729eb142cd033dd38e15394f9479c905`.

Fresh read-only EE reopening succeeded for **all 36 manifest asset versions**,
using Dayal's existing credentials. Current downstream assets also underwent
full-domain per-band mask/sentinel reductions; Parth aligned_v4 class-code
histograms contained only 0..4. These are input-integrity checks, not transition
or thermal statistics. Full-domain mask totals must not be used as the in-AOI
denominator. EE has no GeoTIFF nodata tag: the downstream Drive TIFF nodata and
mask encoding remain unverified because those copies are not local.

Final audit: **24 verified compatible**, **12 verified incompatible**; no
wholly inaccessible product asset rows. Ten downstream TIFF copies remain
unreopened, explicitly separate from asset verification. See
[`input_audit.csv`](input_audit.csv) and its detailed JSON. Dayal pilot v1 has
an extra west column (785610 instead of 785640; 401 instead of 400 columns).
Parth aligned_v2/v3 have 1099×1119 dimensions instead of 1100×1120, with east
809610 instead of 809640 and south 1399770 instead of 1399740. Parth aligned_v4
and Navya current assets match all six coefficients/dimensions/bounds.

The audit was rerun after its implementation changes, then real validation was
rerun against its final hash. No producer manifest, configuration or raster was
modified or silently resampled. Local file resolution rejects stale manifest
hashes, changed bytes and historical rejected versions even when metadata matches.

## Real GeoPackage checks

Output: [`cells.gpkg`](../../../analysis/change/cells.gpkg), layer `cells`.
ID: `DAYAL_32643_30M_BBOX_V1_300M_V1`; source ID:
`DAYAL_32643_30M_BBOX_V1`; AOI `dayal-bbox-v1`; EPSG:32643.

| Check | Observed result |
|---|---:|
| Reopened cells / unique IDs / valid geometries | 12,211 each |
| Eligible source pixels | 1,202,707 |
| Pixel-based eligible area | 1082.4363 km² |
| Positive-area overlap | 0 m² |
| Eligible pixels assigned exactly once | All |
| Omitted/duplicated eligible pixels | 0 |
| Maximum vertex alignment error | 0 source pixels |
| Real pilot selected global cells | 2,000 |

Validation independently groups eligible pixel indices to get the expected cell
count, reopens the GeoPackage, inverts every cell vertex to source coordinates,
checks every source window and denominator, compares total square area with
the polygon union and checks an assignment array for duplication/omission.
The full 112×110 lattice has 12,320 positions; **109 have zero eligible pixels**
and are intentionally excluded. Every retained geometry remains a 300 m square.
Real dimensions are multiples of ten; partial final blocks are tested separately
with labelled synthetic data.

Real Dayal final/v1 2020 and pilot/v2 2020 stack TIFF metadata were reopened
through manifest-selected audited paths. Full-study affine:
`[30,0,776640,0,-30,1433340]`, 1100×1120. Pilot:
`[30,0,785640,0,-30,1430340]`, 400×500. Mapping every eligible pilot pixel with
global offsets agrees with the selected full-grid IDs `r010_c030`–`r059_c069`.
Detailed measurements and example cell attributes are in
[`validation_real.json`](validation_real.json).

Example full block `r000_c107` has 100 eligible pixels and 0.09 km² eligible
area. Boundary block `r000_c022` has 4 eligible pixels and 0.0036 km² eligible
area, while keeping its canonical square. Its 2/4 coverage passes and 1/4 fails.
This follows the written-plan denominator proposal; teammate agreement is pending.

The real RGB/AOI/grid overlay was rendered and visually inspected in
[`grid_preview.png`](grid_preview.png). The northwest/north boundary close-up
shows square cells continuing across the AOI edge without clipped geometry.
The full-study panel shows the same origin and regular lattice over real 2020
imagery. This preview is a QA aid, not a final map layout.

A separate CLI generation at a temporary destination was reopened and compared
to the delivered grid, by ID. All attributes and exact geometry coordinates
matched, and shuffled records preserved the ID mapping. Byte identity of a
GeoPackage (which includes container metadata) is not required.
[`reproduction.json`](reproduction.json) records the actual result.

## Focused synthetic checks and existing regressions

The new fixtures in `tests/change/test_phase1.py` are explicitly synthetic and
are not reported as real-data results. They check full 10×10 blocks, boundaries,
deterministic IDs under regeneration/shuffling/years/pilot subsets, shifted
origins, shear/CRS/dimension mismatches, eligible boundary denominators, exact
50% retention, below-half exclusion, empty cells, partial edge blocks, nodata,
nonfinite values, numpy/raster masks, independent thermal/optical validity,
polygon holes, manifest trust/path boundaries and changed-byte rejection.

The independent transition sanity fixture contains only
`old=[1,2,3,4]`, `new=[1,1,3,4]`: one 2→1 conversion and three unchanged
observations. No Phase 2 transition implementation was added.

Actual final commands:

```bash
.venv/bin/python -m analysis.change.audit --ee
MPLCONFIGDIR=/private/tmp/gis-phase1-mpl .venv/bin/python -m analysis.change.validate
MPLCONFIGDIR=/private/tmp/gis-phase1-mpl .venv/bin/python -m pytest tests gee/thermal/tests -q
node tests/prep/test_build_stack.cjs
git diff --check
```

**91 Python tests passed**, including **15 focused Phase 1 tests** and the
existing preprocessing, labels, classifiers and thermal checks. Both existing
JavaScript fixture check groups passed. Logs:
[`tests_python.txt`](tests_python.txt), [`tests_javascript.txt`](tests_javascript.txt).
The first focused run found an optional-example assumption in the validator
(a fully eligible synthetic grid has no boundary cell); the validator now
handles absent examples without weakening geometry/partition assertions.
Final Python output has no warnings. Validated dependency versions are in
[`environment.json`](environment.json).

## Remaining agreement and delivery checks

Navya's tables have 1,202,711 eligible pixels and the same **46 differing counts
per year** against this 1,202,707-centre contract. Their cause is not established;
[`navya_denominator_differences.csv`](navya_denominator_differences.csv) retains
all 230 year/cell differences. Empty Navya lattice rows are intentionally absent
from this deliverable. Consumer access/load and acceptance, the exact shared
coverage denominator/mask agreement, team AOI/grid sign-off, downstream TIFF
encoding and temporal source-release choices remain pending. Missing Pulkit
references remain a reference cross-check gap.

**Phase 1 technical success condition is met**: the real fixed grid is generated,
reopened, spatially validated and reproducibly documented against Dayal's
delivered grid. Consumer acceptance and the pending checks above are not claimed
complete. Handoffs are prepared locally in `analysis/change/`; no external
messages or publication were authorized or performed.
