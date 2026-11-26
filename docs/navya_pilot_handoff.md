> Phase 2 update: both years are now producer-ready. Use docs/phase2_handoff.md and the updated two-year check_consumer.js. Consumer access/acceptance remains pending; this earlier Phase 1 record is retained below.

# Navya: real 2020 pilot v2 — consumer access pending

Prepared locally, not sent externally. Dayal has exported, reopened and validated
real inputs. Please test them while signed in with your Google account; your
access has not yet been independently confirmed. **Use v2 only; v1 failed grid QA.**

```javascript
var stack = ee.Image('projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2020');
var qa = ee.Image('projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2020');
var pilotTransform = [30, 0, 785640, 0, -30, 1430340];
print(stack);
print(qa);
print(stack.select('blue').projection());
```

For the actual data-read check, run the full `gee/prep/check_consumer.js` in Code
Editor with your authorized compute project. It reads a real pixel; expected
AC002 sample: lst_k≈314.3228 K, n_opt=5, n_temp=5. Send Dayal the console result
and the Google account used. A printed asset ID alone is not proof of access.
No need for Parth's maps to test temperature or spectral inputs.

Shared root: `projects/gis-landcover-bengaluru-515517/assets`.
Producer project: `gis-landcover-bengaluru-515517`; producing commit `87c1101`.
AOI: `config/aoi.geojson`, WGS84, version dayal-bbox-v1.
Grid: `config/grid.json`; EPSG:32643, 400 columns × 500 rows.
Full-grid offsets: column 300 / row 100, zero-based.
Bounds W,S,E,N = [785640,1415340,797640,1430340] metres.
EE six-number order: xScale,xShear,xOrigin,yShear,yScale,yOrigin.
GDAL order differs: [785640,30,0,1430340,0,-30].

Matching GeoTIFFs on Dayal's machine:
- `/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/stack_2020.tif`
- `/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/qa_2020.tif`

Stack: Float32 [blue,green,red,nir,swir1,swir2,lst_k]; first six are scaled
reflectance and last is scaled kelvin. Do not apply DN scaling a second time.
QA: UInt16 [n_opt,n_temp], zero=no observations, not nodata.
TIFF stack nodata=-9999; EE assets retain per-band masks. Optical/thermal support
is separate; no thermal filling is performed. This real pilot has 200,000 valid
pixel centers per band (100% coverage), with 2–6 observations. Thermal gaps are
supported by code/fixtures but no persistent gaps were observed in this pilot.

EE has fractional mask weights on 1,000 edge pixels. They are valid (mask>0),
not missing; all-pixel binary validity agrees with QA. Default weighted EE
reducers may weight edges fractionally. Use a declared weighting convention;
eligible-pixel coverage uses binary validity and unweighted pixel-center counts.

Season: [2020-01-01,2020-04-01); six actual acquisitions in results/prep/scenes.csv.
Parth ends April 30 exclusive, and his real raster alignment is unverified.
His maps are needed only for class statistics. Full method, actual samples,
checksums, preview and tests: gee/prep/README.md and results/prep/validation.md.

Manifest v2 rows say `consumer_access_pending` until your read check is confirmed.
Do not use v1 rows: they are retained as `validation_failed`, without overwriting
those products. No teammate approval or acceptance is claimed.

Pulkit: 300 m cells must align to 10×10 full-grid pixels (pilot starts c30/r10).
Cell IDs need a consistent full-grid numbering agreement. Recommend eligible
in-AOI pixels as the ≥50% denominator per the written plan; screenshot uses
full-cell area. That consumer agreement is still unresolved.
