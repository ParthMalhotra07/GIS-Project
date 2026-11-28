# Fixed 300 m grid — Phase 1

Original workstream assignment: **Pulkit Pandey**. **Dayal Gupta** took over
this Phase 1 implementation on 2026-11-27 at the user's instruction. Existing
Dayal, Parth, Navya and Pulkit contributions and producer manifests are preserved.
This phase supplies cells, input verification and coverage helpers; later change
analysis, hotspots and report assembly remain outside its scope.

## Install and reproduce

Run from the repository root, using the existing Python environment convention:

```bash
python3 -m venv .venv                         # only if an environment is needed
.venv/bin/python -m pip install -r analysis/change/requirements.txt
export GIS_DATA_DIR="/absolute/path/to/transferred/GIS_DATA_DIR"
.venv/bin/python -m analysis.change.audit
# Optional fresh cloud checks: existing authorized EE credentials and EE API needed.
# Install the optional API if absent: .venv/bin/python -m pip install earthengine-api==1.7.53
.venv/bin/python -m analysis.change.audit --ee
# Existing cells.gpkg is retained: generate at a NEW destination when reproducing.
.venv/bin/python -m analysis.change.grid --output /private/tmp/reproduced-cells.gpkg
MPLCONFIGDIR=/private/tmp/gis-phase1-mpl .venv/bin/python -m analysis.change.validate
MPLCONFIGDIR=/private/tmp/gis-phase1-mpl .venv/bin/python -m pytest tests gee/thermal/tests -q
node tests/prep/test_build_stack.cjs
```

For the initial generation the command was
`.venv/bin/python -m analysis.change.grid`; it writes
`analysis/change/cells.gpkg`, layer `cells`, and `cells.metadata.json`.
The CLI refuses to overwrite an existing grid or sidecar. To validate a newly
generated file, pass `--cells /private/tmp/reproduced-cells.gpkg`.
All modules accept `--root` for a different checkout. Audit and validation accept
`--data-dir`; validation also accepts `--audit` and `--output`.
Unset `GIS_DATA_DIR` falls back to this checkout's `GIS_DATA_DIR/`, recorded
explicitly in the audit. Producer absolute `file://` paths are a fallback after
portable manifest `relative_path` resolution. `drive://` is not a local path.

Grid generation requires `config/grid.json`, its declared `config/aoi.geojson`
and `config/classes.csv`. It works without LULC/environmental TIFFs. Audit reads
`manifests/dayal.csv`, `parth.csv` and optional `navya.csv`. Real validation
resolves Dayal's final/v1 and pilot/v2 **2020 stack** through the manifest and
current audit, including byte checks against the producer records. Cloud audit
uses read-only EE operations; it creates no tasks or exports. It does not
download TIFFs or modify manifests. If credentials are unavailable, use the
local audit and record downstream cloud verification as pending.

Validated Python: 3.13.5. Exact scientific, vector and test versions are recorded
in [`environment.json`](../../results/change/phase1/environment.json).
Fiona 1.10.1 was added to the local virtual environment; no existing dependency
files were changed. `analysis/change/requirements.txt` extends the root convention.

## Spatial contract

The source is Dayal's delivered `DAYAL_32643_30M_BBOX_V1`,
AOI `dayal-bbox-v1`, EPSG:32643, width **1100**, height **1120**.
Bounds (west,south,east,north): `[776640,1399740,809640,1433340]` metres.
Source AOI: WGS84 rectangle `[77.55,12.65,77.85,12.95]`.

| Representation | Coefficients |
|---|---|
| Earth Engine / Rasterio Affine `(a,b,c,d,e,f)` | `[30,0,776640,0,-30,1433340]` |
| GDAL geotransform `(c,a,b,f,d,e)` | `[776640,30,0,1433340,0,-30]` |
| Derived 300 m affine | `[300,0,776640,0,-300,1433340]` |

Analysis grid ID: **`DAYAL_32643_30M_BBOX_V1_300M_V1`**.
`source_grid_id` retains the producer's grid ID. Neither this suffix nor a
matching CRS establishes alignment: every raster is checked against all six
coefficients, dimensions and bounds, with absolute tolerance 1e-7 m and no
relative tolerance. A grid or AOI change requires a new version. SHA256 values
of all three source configurations accompany the output.

The user accepted Dayal's delivered inputs for this implementation. Existing
config still describes the contract as provisional with **no teammate approval**.
This grid is a reproducible Phase 1 deliverable against that exact delivery;
formal team acceptance remains pending.

## Cell IDs and geometry

Index from the **northwest full-study raster origin**, zero-based. Rows increase
south; columns increase east. A global source pixel `(r,c)` maps to
`cell_row=r//10`, `cell_col=c//10`, ID
`f"r{cell_row:03d}_c{cell_col:03d}"`. Three digits is the minimum width, not a
cap. IDs intentionally match Navya's existing convention. Row order, feature/FID
order and year never enter the ID. Join on `(grid_id, cell_id)` across versions.

`source_row_start` and `source_col_start` are inclusive integer offsets;
`source_row_stop` and `source_col_stop` are **exclusive**, capped at declared
source dimensions. A full block is 10×10 pixels. Partial east/south blocks keep
a full 300 m square but never gain padded eligible pixels. Cells with no eligible
pixels are absent. AOI-edge squares are **not clipped**: canonical squares retain
Queen adjacency through side/corner touching. Missing empty cells have no study
data and are not retained as artificial neighbours.

```python
import fiona
from analysis.change.grid import load_contract, pixel_to_cell, select_window

grid, aoi, config = load_contract()
with fiona.open("analysis/change/cells.gpkg", layer="cells") as source:
    features = list(source)
print(pixel_to_cell(grid, [100, 599], [300, 699]))  # r010_c030, r059_c069
p = config["pilot_grid"]
pilot_cells = select_window(grid, features, row=p["row_offset"],
    col=p["col_offset"], height=p["height"], width=p["width"])
```

Pilot selection uses global geometry and IDs. For local pilot pixel `(r,c)` add
`(100,300)` before mapping. The accepted 400×500 pilot selects **2000** cells,
`r010_c030` through `r059_c069`. A pilot that cuts through a cell selects the
whole original square and preserves its full-study denominator. Do not treat
unobserved pixels outside such a pilot as validated full-cell observations;
do not silently shrink the denominator. `coverage()` requires full-domain masks
to prevent this mistake. Pilot-only completeness needs its own explicitly named
observation-window statistic, outside this Phase 1 utility.

## Eligibility and coverage proposal

Eligibility uses source pixel **centres** inside/on the WGS84 AOI, within the
declared raster domain. Dayal's full-study rectangle implementation
`gee.prep.final.eligible_pixels` is reused: UTM centres are inverse-transformed
to WGS84 with `always_xy=True`. This exactly preserves the existing boundary
contract. General polygon/hole support uses point intersection with those same
WGS84 centres. The preview transforms a densified WGS84 outline into UTM;
straight projected corner-to-corner edges are not used to approximate eligibility.

```text
eligible_pixel_count = in-domain source pixels whose centres lie inside/on AOI
valid_pixel_count    = eligible pixels valid for the selected variable/joint mask
valid_fraction       = valid_pixel_count / eligible_pixel_count
retained             = valid_fraction >= 0.5
eligible_area_km2    = eligible_pixel_count * 900 / 1_000_000
```

Zero denominators are excluded from cells and coverage results; no value or
successful threshold is fabricated. Exactly 50% passes (integer check
`2*valid_pixel_count >= eligible_pixel_count`). Area is a pixel-based analytical
area, not clipped polygon area or geodesic area.

Examples: 50/100 passes; 49/100 fails. A boundary cell with 40 eligible pixels
passes with 20 valid and fails with 19. Real `r000_c022` has **4** eligible
pixels, area **0.0036 km²**: 2/4 passes, 1/4 fails. Its square is still 0.09 km²;
using 2/100 would incorrectly reject it under the written plan.

Screenshots used full-cell area as denominator; the written plan uses eligible
in-AOI pixels. This implementation follows the **written plan proposal** and
Dayal's documented centre mask. Navya's tables already use an in-AOI denominator,
but have **46 differing boundary counts per year** and include empty cells.
See [`navya_denominator_differences.csv`](../../results/change/phase1/navya_denominator_differences.csv).
No Navya/Pulkit agreement with the exact shared mask is claimed. Confirm this
formula, boundary examples and the difference table with both consumers before
publishing integrated statistics.

Thermal validity uses **only `lst_c`** nodata and mask. Optical validity uses only
the requested optical bands. Joint validity intersects all required per-band
masks; apply the AOI eligibility mask independently in every case. Continuous
nodata is -9999; LULC nodata is 0. Honour masks **and** sentinels/nonfinite values,
including numpy masked arrays. Thermal gaps must not erase optical validity.

```python
import rasterio
from analysis.change.coverage import coverage, raster_validity
from analysis.change.grid import eligible_pixels

# This file must first pass manifest-resolved input audit and full-grid alignment.
with rasterio.open("/absolute/path/to/env_2020.tif") as source:
    lst_valid = raster_validity(source, grid, ["lst_c"])
    joint_valid = raster_validity(source, grid, ["lst_c", "ndvi", "ndbi", "ndwi"])
lst_coverage = coverage(grid, eligible_pixels(grid, aoi), lst_valid)
```

## Input verification and handoff

[`input_audit.csv`](../../results/change/phase1/input_audit.csv) is the concise
table; the JSON beside it retains actual paths, versions, declared producing
commits, metadata, masks, hashes and limitations. All four audit categories are
defined even when their final count is zero. A verified EE asset and an
unreopened Drive TIFF have different verification levels in the same product row.
The resolver never treats cloud metadata as proof of local bytes.

```python
from pathlib import Path
from analysis.change.audit import resolve_verified
path = resolve_verified(Path.cwd(), Path("GIS_DATA_DIR"),
    Path("results/change/phase1/input_audit.json"), owner="dayal",
    product="stack", year=2020, scope="final", version="v1")
```

Known gaps: downstream Drive TIFFs are not local; Parth's exact source season
needs confirmation; Navya's published January–April/Landsat 9-only 2025 workflow
differs from Dayal's January–March/mixed Landsat 8+9 2025 release. Spatial
compatibility does not establish temporal comparability. Historical Dayal pilot
v1 and Parth aligned_v2/v3 are incompatible and excluded; use pilot/v2 and
aligned_v4 respectively. No producer raster was resampled.

The supplied attachment contains only the request text. Pulkit's referenced ZIP,
plan and source-links file were absent from it, the repository and the checked
local reference locations. The shared project guide and existing decision/handoff
records were read as references; embedded start prompts were not executed.
Supply those missing reference documents for a later reference cross-check;
their absence does not prevent implementation of the explicit task contract.

See [`handoff_navya.md`](handoff_navya.md),
[`upstream_findings.md`](upstream_findings.md) and the
[`real validation record`](../../results/change/phase1/validation.md).

## Phase 2 — mapped transitions, class areas and built-up change

Implemented by **Dayal Gupta**, continuing Pulkit Pandey's assigned workstream.
The Phase 1 grid/mask and producer artifacts are preserved. Consumer access or
the later 300 m cell-retention agreement does not gate full-pixel transitions.
No 50% cell filter is applied to these pixel-level results.

### Inputs and setup

Use the environment above, plus the optional authenticated EE client if the
five LULC TIFFs are unavailable locally:

```bash
.venv/bin/python -m pip install -r analysis/change/requirements.txt
.venv/bin/python -m pip install earthengine-api==1.7.53
export GIS_DATA_DIR="/absolute/path/to/GIS_DATA_DIR"
```

`--lulc-version aligned_v4` is explicit and mandatory; the code selects exactly
five `product=lulc,scope=final` manifest rows, one per target year. It does not
infer the newest version, mix scopes, or use rejected aligned_v2/v3 products.
Manifest local paths are tried first. Otherwise `--download-ee` reads the actual
manifest EE images on their verified native grid. Exact Byte values and a
separate `source_mask > 0` band are downloaded in strips using the existing
preprocessing downloader. Source-mask values are written as an internal raster
mask, and nodata 0 is additionally excluded. No producer image, Drive file or
manifest is overwritten; no exports, thumbnails or rendered maps are substituted.
TLS certificate verification remains enabled using the installed CA bundle.

Consumer cache:
`$GIS_DATA_DIR/consumers/pulkit/lulc/aligned_v4/lulc_YYYY.tif`, accompanied by
`lulc_YYYY.source.json`. Sidecars bind each file's SHA256 to the exact manifest
row, manifest hash, source asset metadata and transport. Existing copies without
matching provenance or with changed bytes are rejected. These are **consumer
copies of the EE assets**, not claims to have reopened Parth's Drive TIFFs.

Every source is reopened and checked for the exact full-study CRS, all six
affine coefficients, bounds/dimensions, a single Byte `class_id` band, nodata 0,
the raster mask and all unmasked class values. Unknown/noninteger/nonfinite
unmasked values fail rather than becoming missing data. Masked values are not
observations. Processing uses aligned 256×256 windows, including partial edge
windows; it does not retain five full rasters and masks in memory.

### Commands: pilot first, then all comparisons

These are the actual release IDs and directories. Commands refuse to replace an
existing run directory. For another reproduction choose new `--run-id` and
`--output` values; the verified cache is reused without cloud access.

```bash
# Synthetic checks, kept separate from real results.
.venv/bin/python -m pytest tests/change/test_transitions.py -q

# Real 2015–2020 pilot from final inputs: global r100/c300, 500 rows × 400 columns.
.venv/bin/python -m analysis.change.transitions run --lulc-version aligned_v4 --mode pilot --run-id phase2-pilot-v1 --output results/change/phase2/pilot/v1 --download-ee
.venv/bin/python -m analysis.change.check_transition_pilot --output results/change/phase2/pilot/v1

# Full study: four consecutive five-year pairs plus 2005–2025.
.venv/bin/python -m analysis.change.transitions run --lulc-version aligned_v4 --mode all --run-id phase2-final-v1 --output results/change/phase2/final/v1

# Reopen persisted outputs and reconcile independently.
.venv/bin/python -m analysis.change.transitions validate --output results/change/phase2/final/v1

# Additional read-only source-transfer check, requiring EE access.
.venv/bin/python -m analysis.change.check_lulc_transfer --run results/change/phase2/final/v1 --output results/change/phase2/source_transfer_validation.json

# Relevant existing and new tests.
MPLCONFIGDIR=/private/tmp/gis-phase2-mpl .venv/bin/python -m pytest tests gee/thermal/tests -q
node tests/prep/test_build_stack.cjs
```

For relocated checkouts use `--root` and `--data-dir`. `validate --output` checks
the recorded output hashes and arithmetic without cloud access. Run metadata
records exact input paths/hashes, source rows/versions, grid/AOI/config hashes,
analysis offsets/dimensions, software, commands and the code state.

### Mask and area contract

```text
eligible        = Phase 1 in-domain pixel-centre AOI mask
valid_year      = source mask > 0 AND class in [1,2,3,4], with nodata 0 excluded
pair_valid      = eligible AND valid_start AND valid_end
all_years_valid = eligible AND valid in every year [2005,2010,2015,2020,2025]
```

Missing pixels are excluded, never unchanged land or class 0. Pairwise areas
may differ. Only `mask_basis=all_years_common` rows form a five-year trend on
one common footprint. `class_area.csv` also has labelled start/end marginals on
each `pairwise` footprint; do not concatenate those into an unlabelled trend.
All boundary observations use whole eligible pixels. Pixel area is verified
from `abs(a*e-b*d)` as 900 m² in projected metres before conversion to 0.0009
km². Incompatible resolution, shear or units are rejected.

Every matrix has 16 rows in fixed from/to order 1..4, including zero counts;
rows are starting class and columns are ending class. The diagonal is unchanged
mapped land; off-diagonal entries are mapped change. Gross built-up gain is
2/3/4→1, loss is 1→2/3/4, net is gain−loss. Annual net change is km² divided
by elapsed years, **km²/year**. `percent_change_from_start` is 100×net pixels /
starting built-up pixels, with a blank result if the denominator is zero.
It is not a compound rate. Empty comparisons carry `status=no_data`, blank
annual/percentage rates and explicit zero valid coverage, not a zero-change
success. Unknown class values never become nodata silently.

### Versioned outputs and evidence

Both `pilot/v1` and `final/v1` under `results/change/phase2/` contain:

- `transitions.csv`: 16 from/to counts and areas per comparison.
- `class_area.csv`: pairwise start/end marginals plus all-years-common trends.
- `builtup_change.csv`: starting/ending/unchanged built-up, gains/losses/net,
  annual net change, comparison area and coverage.
- `comparison_coverage.csv`: eligible, pairwise valid/excluded and common counts,
  areas and fractions.
- `validation.csv`, `validation_summary.json`: count/area/marginal reconciliation.
- `input_audit.json`, `run.json`, `source_snapshot/`: input verification and
  reproducible code/config provenance.

Outputs are staged together, reopened and validated before the complete run
directory is atomically renamed into place. Existing versions are retained.
No apparently complete tables remain at the destination after a failed run.
The baseline Git commit is recorded separately from the uncommitted producing
code: **no producing commit is fabricated**. Exact source snapshots/hashes bind
the run to the local implementation; no local or remote commit was requested.

Actual final result: all five comparisons reopened/reconciled; eligible footprint
1,202,707 pixels (1082.4363 km²), common footprint 1,202,699 pixels
(1082.4291 km²). Pairwise exclusions are 5, 5, 0, 3 and 3 pixels in comparison
order. The independent pilot check matches all 16 counts and common class areas.
See [`Phase 2 validation`](../../results/change/phase2/validation.md),
[`handoff`](phase2_handoff.md) and
[`Pulkit report section`](../../report/sections/pulkit.md).

These are **mapped** transitions. Published RF test OA is 0.85/0.85/0.90/0.70/0.70
across the five years, with only 20 test observations per year and weak/absent
agriculture/barren and water support. Spectral labels are not independent
external validation. Large mapped built-up declines require producer review;
reconciled arithmetic does not validate the real-world change. No uncertainty
interval, error correction or causal urban-growth explanation is invented.

## Phase 3 — annual heat Gi* and five-year persistence

Implemented by **Dayal Gupta** for **Pulkit Pandey's** assigned workstream.
Phase 1 and Phase 2 results remain versioned and intact. This section adds
thermal-only inference; hotspot–transition overlays, 600 m spatial sensitivity,
final layouts and report assembly remain Phase 4 work.

### Dependencies and verified temperature products

```bash
.venv/bin/python -m pip install -r analysis/change/requirements-hotspots.txt
# Needed only for authorised EE consumer downloads:
.venv/bin/python -m pip install earthengine-api==1.7.53
```

Validated additions: **libpysal 4.15.1, esda 2.10.0, numba 0.68.1**. Other exact
versions are in each `run.json`; the installed Getis–Ord/randomization source and
API audit are retained in `results/change/phase3/library_source/` and
`library_api_check.json`. Official references:
[G_Local](https://pysal.org/esda/stable/generated/esda.G_Local.html) and
[Queen](https://pysal.org/libpysal/stable/generated/libpysal.weights.Queen.html).

Select `env,year,final,final` explicitly through `manifests/navya.csv`.
The five source assets are under
`projects/gis-landcover-bengaluru-515517/assets/thermal/final/v1/env_YYYY`.
The manifest's **version is `final`**, while the URI contains `final/v1`.
Do not confuse those identifiers. The named `lst_c` band and its position/units
are checked from descriptions/manifest mapping, with all six affine coefficients,
dimensions, bounds, Float32 dtype, -9999 nodata and per-band masks verified.
No fixed band index is assumed.

If producer local paths are unavailable, `--download-ee` reads the original
Navya Float32 `lst_c` and a separate thermal mask on the native grid into
`$GIS_DATA_DIR/consumers/pulkit/thermal/final/env_YYYY_lst_c.tif` and a provenance
sidecar. These single-band consumer extracts are distinct from the four-band
producer files and unreopened Drive TIFFs. They keep actual Celsius values;
**Dayal's `lst_k` is never substituted**. Existing consumer files must match
their manifest and byte hashes. TLS verification stays enabled. No cloud export
tasks, producer edits, reprojection or independent resampling are performed.

Units are verified at the declared producer-contract/derivation level: manifest
`lst_c=degC`, Navya's source subtracts 273.15 once, and actual sampled/range values
corroborate Celsius. The EE assets do not retain embedded unit/season/execution
properties; this limitation is explicit in the sidecars. Local extracts carry
the declared Celsius unit. No independent temperature calibration is claimed.
Navya's published source season is January 1 inclusive to May 1 exclusive;
2025 uses Landsat 9 only. Do not relabel this as Dayal's January–March workflow.

### Exact commands

Run from the repository root. Existing output destinations are protected; use
new run IDs/paths for another reproduction. The consumer cache can be reused
offline once downloaded and verified.

```bash
.venv/bin/python -m pytest tests/change/test_hotspots.py -q

# Fetch/check Navya products separately if needed.
.venv/bin/python -m analysis.change.thermal_inputs --version final --output results/change/phase3/input_audit.json --download-ee

# Real 2020 pilot: global Phase 1 cells at r100/c300, 500×400 source pixels.
.venv/bin/python -m analysis.change.hotspots run --env-version final --mode pilot --permutations 999 --seed 42 --run-id phase3-pilot-v1 --output results/change/phase3/pilot/v1

# Primary full-study annual inference AND fixed-five-year persistence.
.venv/bin/python -m analysis.change.hotspots run --env-version final --mode all --permutations 999 --seed 42 --run-id phase3-final-v1 --output results/change/phase3/final/v1

# Predeclared whole-year permutation-resolution sensitivity for ALL five years.
.venv/bin/python -m analysis.change.hotspots run --env-version final --mode all --permutations 4999 --seed 42 --run-id phase3-sensitivity-b4999-v1 --output results/change/phase3/sensitivity/b4999/v1

.venv/bin/python -m analysis.change.hotspots validate --output results/change/phase3/pilot/v1
.venv/bin/python -m analysis.change.hotspots validate --output results/change/phase3/final/v1
.venv/bin/python -m analysis.change.hotspots validate --output results/change/phase3/sensitivity/b4999/v1

.venv/bin/python -m analysis.change.compare_hotspot_permutations --primary results/change/phase3/final/v1 --sensitivity results/change/phase3/sensitivity/b4999/v1 --output results/change/phase3/permutation_comparison/v1
.venv/bin/python -m analysis.change.phase3_review --run results/change/phase3/final/v1 --output results/change/phase3/review/v1
```

`hotspots run` builds persistence from the completed annual rows in the same
atomic run. The reusable `persistence()` utility joins by `cell_id` against all
five target years; pilot persistence remains undefined because it contains only
2020. Pilot and full-study neighbourhoods/testing families are different, so
their significance is not interchangeable. All commands, software, source/code
hashes and snapshots are recorded. The implementation is uncommitted; baseline
HEAD is identified separately and no producing-code commit is fabricated.

### Coverage, weights and significance

Use the unchanged Phase 1 canonical 300 m squares and centre-in-AOI mask.
`valid_fraction = valid eligible LST pixels / eligible in-AOI pixels`.
Eligible means **>=0.5**, including exactly half; -9999, nonfinite values and
thermal mask=0 are excluded before the mean. Optical masks do not enter this
test. Keep Celsius for reporting. Eligible finite means are converted once to
positive Kelvin, `mean_k=mean_c+273.15`, for Gi*. Missing values stay null.

Each year independently builds libpysal Queen adjacency on its coverage-eligible
cells. IDs and neighbour lists are explicitly sorted. Islands are logged and
removed before rebuilding the graph. Disconnected components are reported and
share one annual conditional-randomization population and one BH family;
components are not silently analysed with different denominators. The minimum
population is four cells. Empty/too-small/constant inputs and undefined analytical
or conditional-simulation variance produce untested/null inferential fields.
Cells with undefined local statistics remain recorded; they do not become
confirmed non-hotspots.

Call `esda.G_Local` with **`transform='B', star=True, seed=42, n_jobs=1`** and
retain simulations only for the current year. The original Queen diagonal is
zero; Gi* adds unit self weight exactly once. An analytical-only call verifies
the self-inclusive graph, observed statistic and an independent analytical z
formula before randomization. Installed esda 2.10's randomizer extracts self
weights and then zeroes its sparse-cache diagonal in place. A pristine graph
copy and independent calculations prevent that cache mutation from being
mistaken for the actual observed/simulated weight convention.

`z` is **library analytical `G_Local.Zs`**, not `z_sim`. Actual `sim` has shape
`(B,n)` and shares storage with `rGs.T`; runtime checks enforce orientation.
Heating p-values are calculated explicitly:

`p_upper=(1+count(simulated Gi* >= observed Gs))/(B+1)`.

The library's default/folded p-values are not substituted. BH correction is
applied separately within each year to every finite, valid-tested statistic,
including negative-z cells. A hotspot requires **z>0 AND q_bh<=0.05**. Invalid
or untested `hot` is **null**, not false. Actual exceedance counts, all annual
p/q values, ordered graph IDs and one full permutation vector per year are saved.

### Resolution, persistence and outputs

The pre-result plan is `results/change/phase3/permutation_plan.json`: primary
B=999 and whole-year sensitivity B=4999, both seed 42. With 12,211 tests, a
minimum p of .001 can pass BH at rank 245 or above; at B=4999 the floor is .0002
and that rank is 49. Resolution and Monte Carlo variability materially change
some labels. Report both runs; do not select individual cells or thresholds to
increase discoveries. Sequential annual execution caps one Float64 simulation
matrix at 512 MiB (about 466 MiB at B=4999). Large matrices are released after
counts and one example vector are saved. Thread counts are fixed to one; exact
bitwise portability across different NumPy/Numba/hardware versions is not assumed.

Primary persistence requires coverage eligibility **and** a valid test in every
one of the five target years. `persistent=True` means hot in >=3/5. Otherwise a
fully observed/tested cell is nonpersistent; any missing or untested year makes
primary persistence null. `eligible_years`, `tested_years`, `hot_years`, status
and missing-year lists remain separate. No available-year denominator is used.

Each run contains `hotspot_cells.gpkg` (layer `hotspot_cells`, every cell/year
status), `persistence.gpkg` (layer `persistence`), complete `annual_cells.csv`,
`persistence.csv`, `annual_summary.csv`, `excluded_cells.csv`, graph audits,
sample simulations, input audit, `run.json`, source snapshots and
`validation_summary.json`. An empty exclusions CSV is valid when no cell is
excluded. Outputs are staged, reopened and checked before atomic publication to
the local versioned directory. No external publication is implied.

All five primary years have 12,211 coverage-eligible/tested cells, zero exclusions,
and hotspot counts **1467, 1507, 1733, 1555, 1815**. Primary persistence has
**970 persistent / 11,241 nonpersistent / 0 undefined** cells. The B=4999 counts
are **1580, 1883, 1880, 1809, 1817**, with **1162 persistent**; 204 persistence
flags differ. This is a material sensitivity, not a claim of stable labels.
The 2020 pilot has 169 hotspots in its separate 2000-cell testing family.

See [`Phase 3 validation`](../../results/change/phase3/validation.md),
[`Navya handoff`](phase3_handoff_navya.md), the generated
[`review package`](../../results/change/phase3/review/v1/review.json) and the
appended [`report section`](../../report/sections/pulkit.md).

## Phase 4 — synthesis, 600 m sensitivity and integrated review package

The user authorised Dayal to finish Phase 4 and merge the work into main.
Original producer attribution and all earlier results are preserved. The
integrated report is review-ready with explicit limitations; teammate acceptance
and final submission approval are not implied by the merge.

```bash
.venv/bin/python -m pip install -r analysis/change/requirements-release.txt
export GIS_DATA_DIR="/absolute/path/to/transferred/GIS_DATA_DIR"
.venv/bin/python -m analysis.change.phase4 run --output /absolute/new/phase4-run
.venv/bin/python -m analysis.change.phase4 validate --output results/change/phase4/final/v1
.venv/bin/python -m pytest tests/change/test_phase4.py -q
.venv/bin/python -m pytest tests gee/thermal/tests -q
node tests/prep/test_build_stack.cjs
```

The canonical Phase 4 run is `results/change/phase4/final/v1/`. The 600 m cells
and raw-source thermal inference are in `scale600/`; B999 and B4999 are separate.
IDs are `S600_rNNN_cNNN`, anchored to the same full-study origin and derived from
20×20 source-pixel windows. No 300 m statistics/flags are averaged. The inherited
coverage, Kelvin input, Queen/self, p/z/BH and missing-data conventions remain.

`synthesis/{300,600}m_b{999,4999}/` contains 32 transition rows (16 per group),
built-up group summaries, mutually exclusive exclusion areas, validation and
exact provenance. Inside/outside uses endpoint-valid 2005/2025 pixels in
definitively persistent/nonpersistent cells. Unknown persistence is excluded.
`within_group_fraction` measures transition composition within a group's valid
area; `share_of_transition_across_definitive_groups` measures allocation of one
transition across groups. Empty denominators remain missing. Integer source
windows map pixels to groups; display overlap is never used for counting.

`scale_comparison_b*.csv` compares tested/eligible and significant-hotspot areas;
`common_footprint_b*.json` compares persistence on the common definitive source
footprint. `common_footprint_synthesis/` recomputes both scales' transition groups
on that same footprint. Primary persistent eligible area is 85.3056 km² at 300 m
and 47.4012 km² at 600 m, with identical 1082.4363 km² definitive coverage.
B4999 gives 102.6684 and 64.9566 km² respectively. These are material sensitivities.

### Figures and report

```bash
MPLCONFIGDIR=/private/tmp/gis-phase4-mpl .venv/bin/python -m analysis.change.build_phase4_figures --output /absolute/new/maps
.venv/bin/python -m analysis.change.build_phase4_report --figures maps/phase4/v1 --output /absolute/new/report
```

`maps/phase4/v1/` contains 11 final 300-dpi PNGs and editable SVGs, with
`maps/layouts/phase4.json` and the Python builder as editable layout sources.
Every map states CRS/scale/source/season/coverage, uses consistent class colours
and distinguishes untested data. Temperature display is 20–55°C for all years,
with no clipping. `figure_manifest.json` binds source and export hashes.

The integrated Markdown/PDF report is under `report/integrated/v1/`, with its
build manifest and a verified canonical-AOI temperature-summary table. Original
author files are preserved; `report/sections/pulkit_phase4.md` records Dayal's
synthesis. Historical producer milestones and unharmonised Navya boundary tables
are clearly distinguished from current verified inference.

### Actual isolated reproduction

```bash
.venv/bin/python -m analysis.change.reproduce_phase4 run --commit 57a27b2ae43614be10793078b2ab6835e8cefee3 --output /absolute/new/reproduction
```

This command creates a safe temporary clone and fresh venv, installs the exact
70-package environment, copies only the ten manifest-bound consumer TIFFs and
sidecars by hash, runs all relevant tests, regenerates the grid, recomputes real
transition/hotspot pilots, and compares actual values. Frozen verified annual
rows are reused to recompute persistence and synthesis. It does not describe
reopening frozen annual statistics as recomputing them. Source stays clean;
no credentials are copied. Actual passed records are in
`results/change/phase4/reproduction/v1/`. If reproducing from a later commit,
record that exact revision and a new output directory instead.

All destination paths are versioned/protected. New source provenance recognises
clean committed source blobs; old snapshots and historical uncommitted metadata
are preserved. See `results/change/phase4/validation.md` and
`results/change/phase4/release_inventory.json` for detailed evidence and gaps.
