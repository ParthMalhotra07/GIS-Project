# Navya 2020 pilot handoff — pending real inputs

Prepared locally on 2026-11-26; not sent externally.

Available now: `config/aoi.geojson`, `config/grid.json`, preprocessing code and
fixture-verified validation tooling. **No ready raster input is available yet.**

Replace your six pilot placeholders in Earth Engine order with:

`[30, 0, 785640, 0, -30, 1430340]`, CRS `EPSG:32643`.

Pilot grid ID: `DAYAL_32643_30M_BBOX_V1_PILOT_C300_R100_400X500`.
400 columns × 500 rows; full-grid offsets column 300, row 100, zero-based.
Bounds W,S,E,N = [785640,1415340,797640,1430340] metres.
GDAL order differs: [785640,30,0,1430340,0,-30].

Candidate project: `gis-landcover-bengaluru-515517`.
Actual shared asset root, stack_2020 asset ID and qa_2020 asset ID: **unverified**.
Actual TIFF paths: **not produced**. After verified export, use ready pilot rows
in `manifests/dayal.csv` and `$GIS_DATA_DIR/pilot/v1/`; no current URI is usable.

Expected stack: Float32 [blue,green,red,nir,swir1,swir2,lst_k]; first six scaled
reflectance, last scaled kelvin. QA: UInt16 [n_opt,n_temp], zero=no observations.
TIFF nodata -9999, EE assets independently masked per band. Optical pixels
remain usable during thermal gaps; do not apply a seven-band common mask to
index processing. No temperature filling or interpolation is allowed.

Season [2020-01-01,2020-04-01). Parth ends April 30 exclusive, so temporal inputs
are different. His raster affine is also unverified. Parth's maps are needed only
for your class statistics. Your other processing can start once real pilot rows
are ready and you can reopen their assets.

Blocking operation observed after successful OAuth: EE initialization denied
because the account lacks `serviceusage.services.use` on the candidate project.
Parth must grant producer access, confirm registration/storage and provide a
team-readable root; see `gee/prep/README.md` for the precise request and run steps.
Then Dayal must export, reopen, compare every transform coefficient/dimension,
record real scene IDs, per-band coverage and roof/vegetation/water samples,
verify Navya access and promote the pilot records. None of that real validation
is claimed complete by the synthetic tests.

Pulkit coordination remains open: align 300 m fishnet to 10×10 full-grid pixels,
use consistent full-grid cell numbering (pilot starts cell c30/r10), and agree
coverage denominator. Recommend eligible in-AOI pixels per written plan;
screenshot's full-cell denominator differs. No teammate acceptance is recorded.
