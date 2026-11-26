# Dayal Phase 2 handoff — Navya, Parth and Pulkit

Both real pilot years are **producer-ready**. Consumer access and acceptance
remain pending: all recorded EE checks used **Dayal's local OAuth credentials**,
never Navya's. Prepared locally; no teammate messages have been sent.

## Exact assets and files

Project: gis-landcover-bengaluru-515517.
Verified asset root: projects/gis-landcover-bengaluru-515517/assets.
Use v2; rejected 2020 v1 must not be consumed.

```
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2015
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2015
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2020
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2020
```

Matching TIFFs on Dayal's machine:

```
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/stack_2015.tif
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/qa_2015.tif
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/stack_2020.tif
/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/qa_2020.tif
```

Portable relative paths: pilot/v2/{stack,qa}_{2015,2020}.tif under GIS_DATA_DIR.
2015 producing commit: 3aeee998729eb142cd033dd38e15394f9479c905.
2020 producing commit: 87c1101fa9f95ca4727e604bd8530c54e0e77a0f.
GeoTIFF hashes and per-year reopen evidence: results/prep/phase2/<year>/.

## Shared spatial and temporal contract

AOI: config/aoi.geojson, WGS84, dayal-bbox-v1, bounds
77.55–77.85 E / 12.65–12.95 N. Grid metadata: config/grid.json.
CRS: EPSG:32643. Pilot size: 400 columns × 500 rows.
Full-grid offsets: column 300 / row 100, zero-based.
Pilot bounds, west/south/east/north in metres:
[785640,1415340,797640,1430340].

**Earth Engine order** [xScale,xShear,xOrigin,yShear,yScale,yOrigin]:

`[30, 0, 785640, 0, -30, 1430340]`

GDAL order differs: [785640,30,0,1430340,0,-30].
Grid ID: DAYAL_32643_30M_BBOX_V1_PILOT_C300_R100_400X500.
Both years were reopened and checked against every coefficient, bounds and size.
The 1 m export-polygon inset preserves all intended pixel centers and avoids
EE edge-rounding expansion; the required grid itself is unchanged.

Both use January 1 inclusive to April 1 exclusive: [2015-01-01,2015-04-01)
and [2020-01-01,2020-04-01). Four 2015 scenes, six 2020 scenes; exact acquisitions
and product IDs are in results/prep/scenes.csv. This follows the recorded Dayal
fallback; no explicit team decision to extend through April was found.

## Band and mask contract

Stack Float32 order: blue,green,red,nir,swir1,swir2,lst_k.
First six bands are already scaled reflectance; seventh is already kelvin.
Do not apply DN scaling twice. QA UInt16 order: n_opt,n_temp.
Zero QA means no valid observations, not nodata. TIFF stack nodata=-9999;
EE assets preserve independent optical/thermal masks, with no valid sentinel.
No thermal filling/interpolation is performed. Ordered sidecar: gee/prep/bands.json.

EE has fractional weight 0.9647058845 on 1,000 edge pixels per band in each
pilot; they remain valid (mask>0). Coverage uses unweighted eligible pixel
centers, not opacity sums. Local TIFF masks are binary. State the weighting
convention when performing later statistics.

## Actual validation

| Year | Scenes | Optical/thermal valid coverage | QA count range | LST range K |
|---|---:|---|---|---|
| 2015 v2 | 4 | 200,000/200,000 per band, 100% | 1–4 | 296.6482–317.1563 |
| 2020 v2 | 6 | 200,000/200,000 per band, 100% | 2–6 | 296.9114–318.0758 |

Paired valid coverage is 100% per band, calculated from the separate masks;
no masks were forced identical. Samples at three candidate locations agree
between EE and TIFFs for all seven bands in both years. Tiny read-only NDVI/
Celsius smoke calculations also match, using Dayal's credentials. Navya's module
was unavailable, so this is not a test or acceptance of her implementation.

Caveats: the 2015 lake candidate has a stronger NIR/vegetation response in the
seasonal median than the 2020 candidate. Its first-scene QA still identifies
valid water. These are mixed, time-varying candidate pixels, not ground truth.
One QA-valid 2015 SWIR2 pixel is 1.01635; negative blue values also occur. They
were retained and flagged in quality_flags.json, not silently clipped or masked.
No persistent composite thermal gaps occur here; gap behavior is fixture-tested.

## Loading and checks

Navya: run **gee/prep/check_consumer.js** in Code Editor using your own account
and authorized compute project. It loads all four actual IDs, prints projections
and reads real raw and minimally derived samples. Return both years' console
results and account identity to Dayal; no access result is assumed in advance.
At the roof candidate, expected Celsius/NDVI smoke values are approximately:
2015: 37.59069 / 0.347537; 2020: 41.17278 / 0.250249.
This script exports nothing and does not replace your module.

Producer verification commands (run from the repo with installed requirements):

```bash
export SSL_CERT_FILE="$(.venv/bin/python -m certifi)"
for year in 2015 2020; do
  .venv/bin/python -m gee.prep.pilot verify --year "$year" --results-dir "results/prep/phase2/$year" --producer-ready
  .venv/bin/python -m gee.prep.phase2 smoke --year "$year"
done
.venv/bin/python -m gee.prep.phase2 compare
```

These exact producer checks were run under Dayal's credentials. They reuse
existing assets, compare existing TIFF data without overwriting them, and record
producer readiness separately from pending consumer checks. Do not submit
existing v2 IDs again. Full install/run instructions: gee/prep/README.md.

## Parth and Pulkit coordination

Current Parth assets final/aligned_v2/lulc_2015 and lulc_2020 were reopened
read-only. Both share the full-grid affine; the pilot fits at c300/r100. Their
full extent is 1099×1119 rather than Dayal's padded 1100×1120. This verifies
pilot lattice alignment, not identical full extents. Their source season is not
encoded in metadata; original repo code uses Jan–April, so temporal provenance
still needs confirmation before combined class/temperature interpretation.
No Parth labels, classifiers, maps, metrics or manifest were changed.

Pulkit: 300 m cells are 10×10 source pixels, pilot starts at cell c30/r10,
and cell numbering must use consistent full-grid IDs. Recommend eligible
in-AOI pixels for the ≥50% coverage denominator; screenshot uses full-cell
area. That agreement remains open; no Pulkit acceptance is claimed.

Evidence: results/prep/phase2/validation.md, comparison.json, paired_coverage.csv,
band_distributions.csv, qa_histograms.json, per-year validation_real.json,
consumer_smoke.json, source_sample.json, and consumer_access.json.
