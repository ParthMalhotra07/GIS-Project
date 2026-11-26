# Dayal 2020 Landsat pilot — real v2 delivery

**v2 assets and GeoTIFFs reopened and validated. Consumer access pending.**
The owner reports sharing with Navya/Pulkit; Navya's actual account/read result
has not been confirmed. Manifest status is `consumer_access_pending`, not ready.
Phase 1's complete downstream-access success condition remains pending that check.

## Exact inputs and outputs

Project: `gis-landcover-bengaluru-515517`.
Verified producer asset root: `projects/gis-landcover-bengaluru-515517/assets`.
Configuration: `config/earthengine.json`. Producing commit:
`87c1101fa9f95ca4727e604bd8530c54e0e77a0f`.

Use **v2 only**:

```
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2020
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2020
```

Actual matching local files:

```
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/stack_2020.tif
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/qa_2020.tif
```

Portable paths: `$GIS_DATA_DIR/pilot/v2/{stack,qa}_2020.tif`.
GeoTIFFs are ignored by Git. `results/prep/checksums.json` records SHA256 hashes.
Asset metadata, tasks, source acquisitions and exact producing commit are in
`results/prep/validation_real.json`, `tasks.json`, `scenes.csv`, and `run.json`.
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

Season: **[2020-01-01,2020-04-01)**. Six real L2SP acquisitions, WRS 144/51:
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

## Actual validation results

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
.venv/bin/python -m gee.prep.pilot verify
.venv/bin/python -m gee.prep.probe_source
.venv/bin/python -m pytest tests/ -q
node --check gee/prep/build_stack.js
node tests/prep/test_build_stack.cjs
```

Existing run.json refers to actual v2 assets. **Do not submit duplicate exports.**
`verify` reopens remote products, downloads and reopens TIFFs, checks data and
writes real coverage/samples/checksums, keeping status consumer_access_pending.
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

Optional Code Editor implementation: `build_stack.js`, YEAR=2020,
REGION_MODE=pilot. Generate config from JSON using `pilot code-editor` with the
verified root, inspect existing exact IDs/task descriptions, and never start
that script for existing v2 destinations. The CLI is the recorded export route.

## Navya access check and remaining coordination

Run **`gee/prep/check_consumer.js`** in Code Editor as Navya, using her authorized
EE compute project. It opens the exact v2 assets, prints grid metadata and reads
real pixel values. Return the console data-read result and Google account identity.
This check may test pending assets; processing handoff becomes ready only after
confirmed consumer access. `promote` retains its strict reopening/site-review/
observed-reader gate; inherited IAM needs an actual recorded consumer check or
observable output permission, not an assumed ACL.

OAuth and producer exports work. Project IAM cannot be inspected by this account:
Console lacks resourcemanager.projects.getIamPolicy, and the API route's Resource
Manager service is disabled. Virtual /assets has no asset-level ACL; explicit
folder/output ACLs do not prove inherited consumer access. No access changes or
external messages were performed. Owner-reported sharing remains recorded as such.

Parth: Drive lookup found no accessible lulc_2020.tif; no real LULC metadata was
reopened. CRS/scale/grid_id do not prove alignment. No Parth code, labels, models,
metrics, maps or manifest changed. His maps are only needed for class statistics.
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
