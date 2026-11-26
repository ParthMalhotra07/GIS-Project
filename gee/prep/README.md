# Dayal Phase 1: 2020 Landsat pilot

**Status: producer project/root access verified; real pilot export and consumer verification in progress.**
Do not run Navya on a pending manifest entry. No pilot assets or TIFFs exist yet.
Verified producer project: `gis-landcover-bengaluru-515517`.
Verified root: `projects/gis-landcover-bengaluru-515517/assets`.
See `config/earthengine.json`. Project IAM sharing is owner-reported; independent
Navya read verification remains required before ready promotion.

## Access history and consumer check

On 2026-11-26, official CLI OAuth completed and saved local credentials (never
committed). API initialization then failed: caller lacks permission to use the
candidate project, specifically `serviceusage.services.use`. The browser account
could not find this project in the existing-project picker. That is not evidence
that registration or the earlier storage failure has been fixed.
See `results/prep/access.json` for the actual API error.

Ask Parth, as the presumed project owner (ownership itself is not verified):

> Please grant my signed-in Google account Service Usage Consumer
> (`roles/serviceusage.serviceUsageConsumer`) and Earth Engine Resource Writer
> (`roles/earthengine.writer`) on `gis-landcover-bengaluru-515517`.
> Confirm the Earth Engine API is enabled, the project is registered for our
> appropriate academic/noncommercial use, and project asset storage works.
> Provide an existing team asset folder/root that Dayal can write and Navya can
> read, plus its actual permissions. Give Navya access to use a compute project
> and read the pilot. Also provide the actual `lulc_2020.tif` from GIS_LULC for
> affine metadata inspection; the manifest's Drive URI alone is insufficient.

No permission changes, project registration, or external messages were performed.
After the owner reported granting access, initialization and listing the virtual
asset root succeeded on 2026-11-26. The virtual `/assets` root has no asset ACL.
The existing `final` folder has an empty explicit ACL; project IAM may grant
inherited access. Reading the project IAM policy is unavailable to this account
(`resourcemanager.projects.getIamPolicy` missing in Console; Resource Manager
API disabled for the API route). These limitations do not prevent exporting.
No ready claim is made until real output read permission or a consumer check is observed.

Project use needs Service Usage Consumer plus appropriate EE permissions;
[official access control](https://developers.google.com/earth-engine/guides/access_control).
The minimum consumer role is EE Resource Viewer plus Service Usage Consumer on
the project used for computations; Dayal needs Writer to export.

If login needs repeating, run locally (do not paste credentials into chat):

```bash
cd /Users/dayalgupta/Desktop/GIS-Project
python3 -m venv .venv
.venv/bin/python -m pip install -r gee/prep/requirements.txt
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
.venv/bin/earthengine authenticate --auth_mode=localhost
```

The trusted CA bundle is needed by this machine's Python urllib. TLS verification
stays enabled. Login and successful `ee.Initialize(project=...)` are separate
checks. [Official authentication guide](https://developers.google.com/earth-engine/guides/auth).

## Grid and season

AOI: `config/aoi.geojson`, WGS84 rectangle [77.55,12.65,77.85,12.95], version
`dayal-bbox-v1`. Exact metadata: `config/grid.json`; decisions and approval gaps:
`docs/decisions/aoi.md`. No teammate approval is recorded.

| Parameter | Full grid | Pilot grid for Navya |
|---|---|---|
| CRS | EPSG:32643 | EPSG:32643 |
| EE affine | [30,0,776640,0,-30,1433340] | **[30,0,785640,0,-30,1430340]** |
| Columns × rows | 1100 × 1120 | 400 × 500 |
| Bounds W,S,E,N (metres) | [776640,1399740,809640,1433340] | [785640,1415340,797640,1430340] |
| Full-grid offsets (col,row) | (0,0) | (300,100), zero-based |
| grid_id | DAYAL_32643_30M_BBOX_V1 | DAYAL_32643_30M_BBOX_V1_PILOT_C300_R100_400X500 |

EE order: `[xScale,xShear,xOrigin,yShear,yScale,yOrigin]`.
GDAL pilot geotransform order: `[785640,30,0,1430340,0,-30]`.
The six **pilot** numbers Navya must use are `30, 0, 785640, 0, -30, 1430340`.
Pilot includes 200,000 eligible AOI pixel centers; this is geometry-derived,
not a measurement of valid Landsat coverage. Roof, vegetation and water sample
candidates in `config/pilot_samples.csv` fall in this window; class interpretation
requires real imagery review and is not inferred from their names.

Date window: **2020-01-01 inclusive to 2020-04-01 exclusive**.
Parth's code ends 2020-04-30 exclusive. This unresolved difference means the
pilot does not have identical temporal inputs to his maps. His real raster
alignment remains unverified; his matching grid_id/CRS/scale proves nothing
about the affine origin. No Parth implementation was run or modified.

## Preprocessing contract

`build_stack.js` is the Code Editor implementation with explicit YEAR=2020 and
REGION_MODE=pilot. `pilot.py` provides the matching Python adapter and resumable
CLI. Only this year and window are in scope; other years are not implemented.

Source: `LANDSAT/LC08/C02/T1_L2`, `PROCESSING_LEVEL=L2SP`, AOI/date filter.
Empty collections fail before median/export; metadata is retained before median.
No cloud-cover percentage prefilter removes otherwise usable observations.

Ordered sidecar: `gee/prep/bands.json`.

| Output | Band order | Type | Units | Nodata |
|---|---|---|---|---|
| stack_2020 | blue,green,red,nir,swir1,swir2,lst_k | Float32 | reflectance first six; kelvin last | TIFF -9999; EE per-band masks |
| qa_2020 | n_opt,n_temp | UInt16 | observation counts | none; zero=no observations |

SR_B2–SR_B7 map to the six optical names, with `DN*0.0000275-0.2`.
ST_B10 maps to lst_k, with `DN*0.00341802+149`.
Reject fill before scaling. QA_PIXEL bits 0–5 exclude fill, dilated cloud, cirrus,
cloud, shadow and snow; water bit 7 is retained. QA_RADSAT must equal zero
(conservative: includes terrain occlusion rejection). Optical validity is the
joint mask and non-fill DN of all six SR bands. Temperature has its own source
mask and non-fill DN. Each group's median/count is independent; missing ST
never removes otherwise valid optical data. No interpolation or thermal filling.
Negative scaled optical reflectance is retained when QA-valid.

[Official Earth Engine Landsat 8 catalog](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2),
[USGS temperature scaling](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature),
[USGS persistent ASTER GED gaps](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature-data-gaps-due-missing-aster-ged).

**EE assets preserve each band's native validity mask.** They are never
`unmask(-9999)` on export. Thus the sentinel cannot be a valid EE observation.
For TIFF delivery only, fill each band's missing values separately with -9999
and encode the GeoTIFF nodata tag. Never intersect all seven masks before
export; never treat QA zero as nodata. Reopening checks masks against each
band's counts and tests that EE exposes no valid -9999 values.

## Exact run steps after IAM is fixed

1. Use the existing local OAuth login; rerun the authentication command only if
   needed. Obtain the **actual** asset root from Parth, and set `EE_ASSET_ROOT` to
   that exact string. Set `EE_TEAM_READER` to Navya's actual root ACL principal
   as returned by Earth Engine (no email/ID is assumed here).
2. Run the read-only preflight, which inventories matching tasks and roots:

```bash
.venv/bin/python -m gee.prep.pilot preflight
```

Preflight requires readable storage. It separately records teammate access; project
IAM inheritance that is absent from an asset ACL needs a real consumer access
check and recorded evidence, never an invented ACL. Export may proceed independently,
with ready promotion still gated on observed consumer access. No public sharing is
requested. Commit the verified configuration/evidence before submission, so the
recorded producing commit names the actual code and grid. Preserve previous
versions and every existing manifest row. An existing run.json must be resumed.

3. Recommended local route (no Parth training/automation):

```bash
export GIS_DATA_DIR=/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR
.venv/bin/python -m gee.prep.pilot submit --version v1
.venv/bin/python -m gee.prep.pilot monitor
.venv/bin/python -m gee.prep.pilot verify
```

`submit` requires a clean committed tree, checks existing outputs and matching
tasks before submitting either product, creates missing pilot folders only under
the observed root, and persists each task ID immediately in results/prep/run.json.
Asset IDs are derived only then as `<verified_root>/pilot/v1/stack_2020` and
`<verified_root>/pilot/v1/qa_2020`; those are templates, not current usable IDs.
Stack and QA use identical explicit crs/crsTransform and projected region;
no scale parameter is used. The exact rectangular region/affine determines
400×500 pixels (reopening enforces that dimension).

`monitor` saves states every 30 seconds and stops on completed or failed/cancelled
outputs. Completion alone never marks a manifest ready. If interrupted, inspect
run.json and tasks.json, resume monitor/verify, never submit again.
`verify` reopens each actual asset, downloads small matching TIFFs to
`$GIS_DATA_DIR/pilot/v1/{stack,qa}_2020.tif`, writes nodata/descriptions/units,
and reopens the TIFFs. No local TIFF is committed to Git.

Evidence generated from real inputs:
- results/prep/scenes.csv: exact acquisitions/product IDs before composite.
- results/prep/coverage.csv: valid count and fraction per band, same eligible
  in-AOI pixel-center denominator; QA coverage means count>0.
- results/prep/samples.csv: actual seven-band values/QA at the three review
  candidates, compared between reopened EE and TIFF products.
- results/prep/validation_real.json: all grids, metadata, coverage and mask checks.
- results/prep/checksums.json after promotion: local TIFF SHA256 checksums.

Inspect actual roof/vegetation/water candidates on real imagery. Where a candidate
is mixed/mislocated, document that limitation, choose a supported replacement in
config/pilot_samples.csv, version/commit it and rerun; never invent a class or
sample. For promotion, supply a review JSON with actual `reviewer`, `reviewed_utc`,
`accepted: true` and substantive `roof`, `vegetation`, `water` observations:

```bash
.venv/bin/python -m gee.prep.pilot promote --site-review /absolute/path/actual_review.json
```

Promotion repeats reopening and access checks, requires the recorded teammate
on each actual output asset ACL (root permissions alone are insufficient),
preserves final/pending rows and
updates only the matching pilot records to ready with actual IDs and producing
commit. The manifest valid_fraction is the intersection of all seven stack
bands (equivalently both QA counts>0) / eligible AOI pixels. Use coverage.csv for
individual optical/thermal support, not the aggregate alone. A review of sample
interpretation is separate from and does not imply Navya accepted the deliverable.

4. Optional Code Editor route, after successful preflight:

```bash
.venv/bin/python -m gee.prep.pilot code-editor --output /tmp/dayal_2020.js
```

Paste the generated script (config injected automatically) into the authorized
project's Code Editor. Inspect existing task descriptions and exact destination
asset IDs first. Do not start duplicates or overwrite existing assets. Run the
script to create asset and Drive tasks, then start and track them. Drive folder
`GIS_DAYAL_pilot_v1` is a proposed destination, not currently verified/shared.
Record actual submitted task IDs, producing commit, scene_count and IDs in the
same run.json schema used by the CLI before monitor/verify. Prefer the CLI route,
which records these automatically. [Exact grid exports](https://developers.google.com/earth-engine/guides/exporting_images).

## Navya loading and alignment check

Read **ready pilot rows only** from manifests/dayal.csv. Currently there are none.
Use their actual asset_uri; do not substitute the full-grid transform.

```javascript
// stackId and qaId must come from READY pilot manifest rows.
var stack = ee.Image(stackId);
var qa = ee.Image(qaId);
print(stack.bandNames());
print(stack.select('blue').projection());
print(qa.select('n_opt').projection());
// Defensive per-band remasking also works for any future sentinel-coded input.
stack = stack.updateMask(stack.neq(-9999));
var pilotTransform = [30, 0, 785640, 0, -30, 1430340];
// Reuse this affine and EPSG:32643 in every environmental pilot export.
// lst_k is already scaled kelvin; do not apply the DN scale twice.
```

Check every band projection, dimensions, bounds and transform, not just blue or
nominal scale. For local files, run validate_pair or the verify command.
Use each optical group's mask for indices and the independent lst_k mask for
thermal processing. No indices/statistics are implemented in this phase.
Parth maps are only needed for class statistics; Dayal pilot delivery is otherwise
independent of their availability.

## Tests and coordination

```bash
.venv/bin/python -m pytest tests/ -q
node --check gee/prep/build_stack.js
node tests/prep/test_build_stack.cjs
.venv/bin/python -m gee.prep.pilot inspect-parth --parth-file /absolute/path/lulc_2020.tif
```

Synthetic tests are under tests/prep; temporary rasters are pytest fixtures.
They test both actual JS/Python mask/scale functions, independent counts/medians,
empty collections, exact grids, band/unit/nodata contracts and deliberate
shift/count corruption. They are never substituted for real evidence.

Pulkit: 300 m cells must be full-grid aligned 10×10 pixel blocks; pilot starts at
full cell column 30, row 10 and spans 40×50 cells. Proposed stable IDs use full-grid
zero-based row/column, pending numbering agreement. Screenshot denominator is
full-cell area; written plan is eligible in-AOI pixels. Recommend the latter,
exclude empty cells and report valid/eligible counts. No acceptance is claimed.

See docs/navya_pilot_handoff.md and results/prep/validation.md for current gaps.

## Real v1 rejection and v2 correction

Reopening v1 found 401 columns with xOrigin=785610, rather than the unchanged
required 400 columns with xOrigin=785640. It also found that list-valued units
and band-order properties were omitted by asset export. v1 is rejected and
preserved under results/prep/rejected/v1 and in the manifest as validation_failed.
Do not consume v1.

The v2 exporter uses an explicit 1 m inset at each projected export-region edge:
[785641,1415341,797639,1430339]. This inset is smaller than the 15 m distance
from the outer grid boundary to the nearest pixel center, so every one of the
200,000 intended centers remains included. It prevents numerical boundary
expansion when EE transforms the region. The target affine, bounds and size
remain unchanged and must still pass reopening checks. Units and band order
are encoded as scalar JSON strings and must decode to the required arrays.
