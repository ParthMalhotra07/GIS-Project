# Dayal Landsat preprocessing

## Current shared contract: v2

The current `config/grid.json` fixes the primary annual window at January 1
inclusive to May 1 exclusive. The confirmed AOI, EPSG:32643 grid, 1100 × 1120
dimensions, affine transform, and class codes are unchanged. Use
`gee.prep.shared_contract` and `gee.prep.release` for new source exports.
See [the v2 handoff](../../results/prep/shared_contract_v2/HANDOFF.md).

The older `pilot`, `final`, `phase2`, and `build_stack.js` workflows reproduce
historical January–March products. `pilot.contract()` explicitly reads the
frozen `legacy_grid_v1.json`; it does not describe the current primary window.
Their existing outputs and `manifests/dayal.csv` remain historical evidence.
The new release has its own manifest, `manifests/dayal_shared_contract_v2.csv`.
Manifest evidence paths are relative to the repository root. Each row links
its per-run actual scene IDs/dates, sensor counts and producer validation;
shared coverage/scene-summary CSVs are selected by that row's year and variant.
Refresh only these metadata links offline with
`python -m gee.prep.release link-evidence --version shared_contract_v2`.
The completed denominator investigation is in
[`reconciliation_v2`](../../results/prep/shared_contract_v2/reconciliation_v2/README.md).
`gee.prep.eligibility` supplies the corrected EE full-cell aggregation helper;
use the explicit inverse-centre predicate without vector AOI intersections.
The current merged Pulkit grid already agrees with that canonical rule.
Do not combine historical classifications with v2 temperatures and report
them as matched inputs. Owners must update and rerun dependent analyses.

New source workflow, Windows PowerShell (Python API only):

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -m pip install -r gee/prep/requirements-shared.txt
python -m pytest tests/prep/test_shared_contract.py -q
python -m gee.prep.reconcile_masks
# Directly compare all five historical Navya tables without changing them:
python -m gee.prep.navya_reconciliation
# Optional authenticated read-only reproduction of the historical eligibility path:
python -m gee.prep.navya_reconciliation --probe-legacy-ee
# Completed one-factor investigation and independent point controls:
python -m gee.prep.denominator_investigation
python -m gee.prep.denominator_points
python -m gee.prep.denominator_investigation --summarize
python -m gee.prep.denominator_exports
# Skip authentication if an authorized EE session is already active.
python -c "import ee; ee.Authenticate()"
# Commit the producing source/config before submission. Existing versions fail closed.
python -m gee.prep.release submit --version NEW_UNIQUE_VERSION
python -m gee.prep.release status --version NEW_UNIQUE_VERSION
# Run verify after every task reports COMPLETED.
python -m gee.prep.release verify --version NEW_UNIQUE_VERSION --data-dir C:/GIS_DATA_DIR
```

On this checkout use `.venv/bin/python` with `PYTHONIOENCODING=utf-8`.
`requirements-shared.txt` and the current release modules do not use rasterio
or `earthengine.exe`. Historical regression tests still use their historical
dependencies. No new authentication is needed for the recorded v2 run.

The v2 stack keeps seven float32 bands, per-band validity, reflectance/K units,
and -9999 GeoTIFF nodata. EE stack assets retain per-band masks. QA is uint16
with **three** bands: `n_opt`, `n_temp`, `eligible`. Zero is a meaningful count;
the explicit eligibility band distinguishes outside-AOI pixels in local QA
files, which have no nodata sentinel. Consumers must read QA by name, rather
than assume the legacy two-band schema. EE QA is masked outside the AOI.

QA_PIXEL water remains eligible. Optical saturation only removes optical
observations; LT05 thermal 6L/6H flags only remove thermal observations.
Dropped pixels (LT05) and terrain occlusion (LC08/LC09) remove both domains.
LC08/LC09 QA_RADSAT supplies no thermal saturation bit; native ST masks and
zero DN are also checked. Six optical bands share validity, while thermal
and downstream class validity remain separate. Optical values are not clipped.
All sensors use C2/T1/L2SP, including the 2025 L8-only/L9-only sensitivities.
The source contract records band adapters, scaling, QA bits, and official
data-catalog references. Thermal source sampling is 120 m (L5) or 100 m
(L8/L9); exporting on a 30 m grid adds no independent thermal detail.

Use actual eligible pixel-centre counts per 300 m cell, excluding empty cells.
Annual class fractions use each year's class-valid support. Period comparisons
use the intersection of required endpoint masks and common support for both
endpoints. Preserve 50% for historical hotspot reproduction; new matched-period
primary is 80% joint coverage, with 50%/90% sensitivity. These are shared
contract helpers, not edits to Pulkit's analysis pipeline.

## Phase 4 audit and real pilot reproduction

See the [final handoff](../../docs/phase4_handoff.md) and the
[product audit](../../results/prep/phase4/delivery_audit.csv). Use Python 3.13
and install the repository and preprocessing requirements. No credentials
belong in the checkout. Skip authentication if an authorized session is
active. The project and asset root are recorded in `config/earthengine.json`.

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r gee/prep/requirements.txt
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
# Run only when Earth Engine needs authentication:
.venv/bin/earthengine authenticate --auth_mode=localhost
export GIS_DATA_DIR="$PWD/GIS_DATA_DIR"
.venv/bin/python -m gee.prep.audit_delivery --version v1
.venv/bin/python -m pytest tests gee/thermal/tests -q
```

The audit resolves all ten ready products from the manifest and reopens both
formats. When using transferred files, point `GIS_DATA_DIR` at the directory
above `final/`. A missing local TIFF is an audit failure. Use the published
Earth Engine asset or obtain a matching TIFF, and rerun verification. Use
`relative_path` for local portability and `file_uri` as publisher provenance.

To recompute a pilot, run this from the main checkout. Use a new version only
for a genuinely new audit. The recorded Phase 4 version is
`audit_phase4_2020` and already has task and product records. The final
comparison runs from the main checkout with the original v2 TIFFs accessible
under `GIS_DATA_DIR`.

```bash
repo="$PWD"
audit_dir="$(mktemp -d)"
git clone --no-hardlinks "$repo" "$audit_dir/checkout"
cd "$audit_dir/checkout"
git checkout --detach cbaad0a96c7f292eb4c444095b3d9a48851d5159
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r gee/prep/requirements.txt
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
export EE_ASSET_ROOT="$(.venv/bin/python -c 'import json; print(json.load(open("config/earthengine.json"))["asset_root"])')"
.venv/bin/python -m pytest tests/prep -q
version="audit_2020_$(date -u +%Y%m%dT%H%M%SZ)"
.venv/bin/python -m gee.prep.pilot submit --year 2020 --version "$version" --results-dir "$audit_dir/evidence" --data-dir "$audit_dir/data"
.venv/bin/python -m gee.prep.pilot monitor --year 2020 --version "$version" --results-dir "$audit_dir/evidence"
.venv/bin/python -m gee.prep.pilot verify --year 2020 --version "$version" --results-dir "$audit_dir/evidence" --data-dir "$audit_dir/data" --producer-ready
cd "$repo"
.venv/bin/python -m gee.prep.compare_audit_pilot "$audit_dir/evidence" --output "$audit_dir/comparison.json"
```

The audit export writes only to its distinct version under `pilot/` and its
temporary clone. Existing audit tasks can be tracked with `monitor` using
their original evidence directory. If the source inventory changes,
comparison stops and reports the mismatch. For floating stack values, the
comparison uses absolute tolerance 1e-6 and relative tolerance 1e-7. Masks
and QA counts must match exactly. See the verification record for actual
results and pending teammate checks.

## Phase 3 full-study production

Use [the Phase 3 handoff](../../docs/phase3_handoff.md) for the release paths,
coverage and loading instructions. The production entry point is Python
`gee.prep.final`. The Code Editor export generator below remains for pilots.

| Setting | Full-study final v1 | Pilots v2 |
|---|---|---|
| CRS | EPSG:32643 | EPSG:32643 |
| EE affine | [30,0,776640,0,-30,1433340] | [30,0,785640,0,-30,1430340] |
| Columns × rows | 1100 × 1120 | 400 × 500 |
| Bounds west, south, east, north in metres | [776640,1399740,809640,1433340] | [785640,1415340,797640,1430340] |

The pilot begins at zero-based column 300 and row 100 of the full grid.
The full grid ID is `DAYAL_32643_30M_BBOX_V1`; the WGS84 AOI version is
`dayal-bbox-v1`. All five seasons start January 1 inclusive and end April 1
exclusive. The sources are Landsat 5 in 2005/2010, Landsat 8 in 2015/2020,
and Landsat 8 plus 9 in 2025. Each collection is USGS Collection 2 Tier 1
Level-2, filtered to L2SP. See the official catalogs for
[Landsat 5](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LT05_C02_T1_L2),
[Landsat 8](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2)
and [Landsat 9](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_L2).

Use the Python 3.13 setup below and authenticate Earth Engine with an authorized
account. The configured project and asset root come from `config/earthengine.json`.
To reopen existing exports and rebuild evidence without resubmitting tasks:

```bash
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
.venv/bin/python -m gee.prep.final monitor --version v1
.venv/bin/python -m gee.prep.final verify --version v1
.venv/bin/python -m gee.prep.final publish-evidence --version v1
```

Run `submit --version NEW_VERSION` only for a new release from committed
producing code. Check versioned run records before restarting a session.
`--years` limits commands to specific years. A checked existing TIFF must
match the reopened asset pixel for pixel. Delivery TIFFs are written to
`$GIS_DATA_DIR/final/v1/` (default `GIS_DATA_DIR/final/v1/` in this checkout).
The asset namespace is `projects/gis-landcover-bengaluru-515517/assets/final/v1/`.
Select both product rows per year with `scope=final,version=v1,status=ready`
in `manifests/dayal.csv`. Ready means producer validation passed. Consumer
access has its own record. GeoTIFFs are local files and are ignored by Git.

QA GeoTIFFs use an internal AOI mask and no nodata value. A valid in-AOI
zero means zero valid observations. Outside the AOI, QA stores zero under
the mask. Each stack band has its own mask through the -9999 TIFF nodata
tag, while Earth Engine preserves the native band masks. Only pixel centers
inside the AOI enter the per-band coverage denominator. Stack and QA
manifest `valid_fraction` is the fraction of eligible centers with both
joint optical and thermal support. See `results/prep/coverage.csv` for each
support group and individual band.

# Dayal 2015/2020 Landsat pilots — Phase 2 real delivery

**Both real v2 pilot years are producer-ready after reopening and validation.**
Consumer access/acceptance remains pending separately; all recorded checks used
Dayal's credentials. No Navya credential check or acceptance is claimed.
Phase 2 is complete under its producer-side success condition.

Current handoff: `docs/phase2_handoff.md`.
Current evidence: `results/prep/phase2/validation.md`, `comparison.json`,
`paired_coverage.csv`, year-specific `validation_real.json`/`consumer_smoke.json`.
Manifest `status=ready` now means producer readiness per the explicit Phase 2
instruction. Per-year `consumer_access.json` keeps Navya access/acceptance pending.
This replaces Phase 1's combined `consumer_access_pending` manifest convention.

## Phase 2 commands (use existing exports; do not submit duplicates)

```bash
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
for year in 2015 2020; do
  .venv/bin/python -m gee.prep.pilot verify --year "$year" --results-dir "results/prep/phase2/$year" --producer-ready
  .venv/bin/python -m gee.prep.phase2 smoke --year "$year"
done
.venv/bin/python -m gee.prep.phase2 compare
```

The smoke is a small, read-only Dayal check (NDVI and kelvin-to-Celsius at three
candidate points), not Navya's module. No Navya code is available in this checkout.
It exports no environmental rasters and compares EE results with the local TIFFs.
Direct arithmetic retains QA-valid negative reflectance; a zero denominator is
masked, and missing thermal data does not erase the optical derivation.
[EE's normalizedDifference masks negative inputs](https://developers.google.com/earth-engine/apidocs/ee-image-normalizeddifference).

2015 has four selected L2SP scenes and QA counts 1–4; 2020 has six and counts
2–6. Both have 100% valid coverage per band across 200,000 eligible pilot centers;
paired coverage is also 100%, calculated rather than forced. Full source dates,
per-band distributions, QA histograms and quality flags are in Phase 2 evidence.
The seasonal month/day window remains January 1 to April 1 exclusive.

## Exact inputs and outputs

Project: `gis-landcover-bengaluru-515517`.
Verified producer asset root: `projects/gis-landcover-bengaluru-515517/assets`.
Configuration: `config/earthengine.json`. 2015 producing commit:
`3aeee998729eb142cd033dd38e15394f9479c905`. 2020 producing commit:
`87c1101fa9f95ca4727e604bd8530c54e0e77a0f`.

Use **v2 only**:

```
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2015
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2015
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2020
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2020
```

Actual matching local files:

```
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/stack_2015.tif
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/qa_2015.tif
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/stack_2020.tif
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/qa_2020.tif
```

Portable paths: `$GIS_DATA_DIR/pilot/v2/{stack,qa}_{2015,2020}.tif`.
GeoTIFFs are ignored by Git. `results/prep/phase2/<year>/checksums.json` records SHA256 hashes (the root file preserves Phase 1 hashes).
Asset metadata, tasks, source acquisitions and exact producing commit are in
`results/prep/phase2/<year>/validation_real.json`, `tasks.json`, `scenes.csv`, and `run.json`. Root scene/coverage/sample CSVs retain both years with explicit year/scope/version/commit columns.
No Drive delivery is claimed; matching TIFFs were downloaded from reopened assets.

**v1 is rejected.** Reopening found a 401-column grid with xOrigin=785610,
not the required 400 columns with xOrigin=785640. v1 assets were preserved;
its manifest rows say `validation_failed`. Evidence is in
`results/prep/rejected/v1/`. Never use those v1 inputs.

## Spatial and temporal contract

AOI: `config/aoi.geojson`, WGS84 rectangle 77.55–77.85 E, 12.65–12.95 N;
version `dayal-bbox-v1`. Metadata: `config/grid.json`.
No teammate approval or Parth alignment is inferred; see `docs/decisions/aoi.md`.

| Parameter | Full grid | Pilot for Navya |
|---|---|---|
| CRS | EPSG:32643 | EPSG:32643 |
| EE transform | [30,0,776640,0,-30,1433340] | **[30,0,785640,0,-30,1430340]** |
| Columns × rows | 1100 × 1120 | 400 × 500 |
| Bounds W,S,E,N (metres) | [776640,1399740,809640,1433340] | [785640,1415340,797640,1430340] |
| Full-grid offsets (col,row) | (0,0) | (300,100), zero-based |
| grid_id | DAYAL_32643_30M_BBOX_V1 | DAYAL_32643_30M_BBOX_V1_PILOT_C300_R100_400X500 |

Navya's six pilot placeholders, in **Earth Engine order**:
`[30, 0, 785640, 0, -30, 1430340]`.
Order: xScale,xShear,xOrigin,yShear,yScale,yOrigin.
GDAL geotransform order differs: `[785640,30,0,1430340,0,-30]`.

Target cell bounds and transform are unchanged. To avoid EE region-reprojection
rounding expanding an edge, v2's export polygon is inset 1 m at each edge:
[785641,1415341,797639,1430339]. This is less than half a pixel and includes
all 200,000 intended pixel centers. Reopening verified the exact target bounds,
400×500 dimensions and every band's six coefficients; no check was relaxed.

2015 season: **[2015-01-01,2015-04-01)**; four actual L2SP dates: January 13/29, February 14, March 18.
2020 season: **[2020-01-01,2020-04-01)**. Six real L2SP acquisitions, WRS 144/51:
January 11, January 27, February 12, February 28, March 15, March 31.
Exact product IDs and acquisition timestamps are in `results/prep/scenes.csv`.
Parth's code ends April 30 exclusive, so these are different temporal inputs.
No explicit team season agreement was observed.

## Bands, scaling and masks

Ordered sidecar: `gee/prep/bands.json`; asset properties store scalar
`band_order_json` and `band_units_json` strings, decoded and checked on reload.
List-valued properties were omitted by EE's v1 asset export; v2 fixes this.

| Output | Ordered bands | Type | Units | Nodata |
|---|---|---|---|---|
| stack_2020 | blue,green,red,nir,swir1,swir2,lst_k | Float32 | reflectance first six; kelvin last | TIFF -9999; EE per-band masks |
| qa_2020 | n_opt,n_temp | UInt16 | observations | none; zero=no observations |

Source: Landsat 8 Collection 2 Tier 1 Level 2, `LANDSAT/LC08/C02/T1_L2`,
`PROCESSING_LEVEL=L2SP`, filtered by AOI and dates. Empty collections fail.
Acquisition metadata is retained directly from source images before median.

SR_B2–SR_B7 → blue,green,red,nir,swir1,swir2: `DN*0.0000275-0.2`.
ST_B10 → lst_k: `DN*0.00341802+149`.
Fill is rejected before scaling. QA_PIXEL bits 0–5 exclude fill, dilated cloud,
cirrus, cloud, shadow and snow; bit 7 water is retained. QA_RADSAT must equal
zero (also conservatively excludes terrain occlusion). Optical compositing and
n_opt use joint validity across six SR bands; temperature and n_temp are
independent. No cloud-cover percentage prefilter, thermal filling or interpolation.
Negative scaled reflectance is retained when QA-valid.

EE assets preserve each band's validity. They are never unmasked to valid -9999
on asset export. TIFF conversion fills each missing band independently with
-9999 and sets the nodata tag, preserving optical support during thermal gaps.
The real selected pilot has no persistent composite thermal gaps; gap behavior
is tested with clearly synthetic fixtures, not falsely claimed as a real example.

EE exposes mask weight 0.9647058844566345 on 1,000 edge pixels and 1 on 199,000
pixels per band, caused by the inset boundary. All those pixels are valid.
Validity is **mask > 0**, not mask == 1. All-pixel binary validity agrees with QA,
with zero disagreements. Coverage uses unweighted eligible pixel-center counts.
Default weighted EE reductions can weight those edge pixels fractionally; local
TIFF nodata masks are binary. Consumers must state their weighting convention.
See `results/prep/mask_diagnostics.json` and `validation_real.json`.

## 2020 validation details (2015 and paired results in Phase 2 record)

- Both assets and TIFFs reopened; all bands match CRS, affine, bounds and size.
- Seven stack bands: 200,000 / 200,000 valid pixels each (100%).
- Both QA bands: counts 2–6; zero pixels exceed six source scenes.
- n_temp exceeds n_opt on 67 pixels; the independent groups were not conflated.
- Stack nodata/masks, per-band units and types verified. No valid -9999 in EE.
- 21 sample values (seven bands at three sites) agree between EE and TIFFs.
- Temperature min/max: 296.9114 / 318.0758 K.

| Repository-listed review candidate | lst_k (K) | n_opt | n_temp |
|---|---:|---:|---:|
| AC002, industrial roof context | 314.3228 | 5 | 5 |
| AC007, mixed vegetation/industrial context | 307.2936 | 6 | 6 |
| AC023, Bellandur lake context | 298.8904 | 5 | 5 |

These are mixed 30 m reference candidates, not independent land-cover ground
truth or teammate acceptance. Actual seven-band values: `results/prep/samples.csv`.
RGB/LST/QA preview was rendered and visually inspected:
`results/prep/pilot_2020_preview.png`.

`valid_fraction` in each v2 manifest row means all seven stack bands jointly
valid (equivalently both QA counts>0) / eligible in-AOI pixel centers, here 1.0.
Use per-band `coverage.csv`, not that aggregate alone, when support differs.

## Reproduce verification

Python 3.13 was used. From a clean checkout:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r gee/prep/requirements.txt
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
# Only if local credentials are absent/expired; keep auth codes out of Git/chat:
.venv/bin/earthengine authenticate --auth_mode=localhost
export GIS_DATA_DIR="$PWD/GIS_DATA_DIR"
.venv/bin/python -m gee.prep.pilot verify --year 2020 --results-dir results/prep/phase2/2020 --producer-ready
.venv/bin/python -m gee.prep.probe_source --year 2020 --results-dir results/prep/phase2/2020
.venv/bin/python -m pytest tests/ -q
node --check gee/prep/build_stack.js
node tests/prep/test_build_stack.cjs
```

Existing run.json refers to actual v2 assets. **Do not submit duplicate exports.**
`verify` reopens remote products, downloads and reopens TIFFs, checks data and
writes real coverage/samples/checksums, recording producer status ready when --producer-ready is used; consumer access remains a separate pending record.
`probe_source` independently checks real raw DN scaling and water QA at two sites.
For the optional preview:

```bash
.venv/bin/python -m pip install -r gee/prep/requirements-preview.txt
MPLCONFIGDIR=/tmp/dayal-mpl .venv/bin/python -m gee.prep.preview
```

For a genuinely new pilot version, first archive the previous run/tasks in a
versioned results directory, commit producing code/config, and use a fresh version:
`preflight --asset-root projects/gis-landcover-bengaluru-515517/assets`, then
`submit --version NEW_VERSION --asset-root ...`, `monitor`, `verify`.
Submission requires a clean committed tree and checks existing tasks/assets.
No overwrite is used. Tasks are recorded immediately; failures remain evidence.
Both products use explicit crs and crsTransform, not scale=30 alone.

Optional Code Editor implementation: `build_stack.js`, YEAR=2015 or 2020,
REGION_MODE=pilot. Generate config from JSON using `pilot code-editor` with the
verified root, inspect existing exact IDs/task descriptions, and never start
that script for existing v2 destinations. The CLI is the recorded export route.

## Navya access check and remaining coordination

Run **`gee/prep/check_consumer.js`** in Code Editor as Navya, using her authorized
EE compute project. It opens the exact v2 assets, prints grid metadata and reads
real pixel values. Return the console data-read result and Google account identity.
This check may test pending assets; consumer access/acceptance remains pending until her actual result is received.
Producer readiness is already verified; it does not imply her access. The legacy
Phase 1 promote command is not required for Phase 2 producer readiness.

OAuth and producer exports work. Project IAM cannot be inspected by this account:
Console lacks resourcemanager.projects.getIamPolicy, and the API route's Resource
Manager service is disabled. Virtual /assets has no asset-level ACL; explicit
folder/output ACLs do not prove inherited consumer access. No access changes or
external messages were performed. Owner-reported sharing remains recorded as such.

Parth: Current task destinations exposed real final/aligned_v2/lulc_2015 and
lulc_2020 assets, both reopened read-only. Their full affine matches Dayal's;
the pilot fits at c300/r100. Their full extent is 1099×1119, while Dayal's padded
full grid is 1100×1120. Raster alignment is verified for the pilot, not identical
full extents. Their seasonal provenance is not encoded; original repo code uses
Jan–April, so temporal comparability remains unverified. No Parth code, labels,
models, metrics, maps or manifest changed. His maps are needed only for class statistics.
Pulkit: align 300 m cells to 10×10 full-grid pixels; pilot starts at cell c30/r10
and spans 40×50 cells. Cell-ID numbering needs agreement. Recommend the written
plan's eligible in-AOI denominator for ≥50% validity; the screenshot's full-cell
rule differs. No agreement or approval is invented. These gaps did not block export.

## Official references

- [Landsat 8 bands, QA and scaling](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2)
- [Exact-grid exports](https://developers.google.com/earth-engine/guides/exporting_images)
- [USGS temperature scaling](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature)
- [USGS ASTER GED gaps](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature-data-gaps-due-missing-aster-ged)
- [EE access control](https://developers.google.com/earth-engine/guides/access_control)
