# Phase 2 validation — matching real 2015/2020 pilots

**Phase 2 producer delivery is complete. Consumer access/acceptance is pending.**
Both real pilot years were exported/reused, reopened and verified on the same
spatial and seasonal contract, with reproducible consumer instructions. Every
recorded cloud check ran under **Dayal's cached local EE OAuth credentials**.
No Navya credentials or acceptance evidence were available or used.

## Inspection and Phase 1 prerequisites

Started from clean main c192b14; Dayal_branch was updated from main per the
user's explicit branch/push request. No applicable AGENTS.md was found in repo
or ancestors. README, shared guide, Dayal plan, current config/prep/tests,
manifest, real Phase 1 evidence and task IDs were inspected before edits.
The PDFs/start-prompt references were not treated as additional task requests.

Phase 1 actually delivered 2020 v2 assets and TIFFs, producing commit
87c1101fa9f95ca4727e604bd8530c54e0e77a0f. v1 was rejected for an extra west column;
those assets/records remain preserved and unusable. Consumer access had not been
verified. No Navya code exists under gee/thermal in this checkout.

Current inventory (initial_inventory.json) showed completed 2020 tasks
EKDMMEXGFPB3CJ5XJT5PLBDZ / XXVLFMTEFBG6MZWDG64MSZAX and no Dayal 2015 export.
The existing 2020 v2 products were reused, not re-exported. Both assets were
reopened under Dayal's credentials; matching downloaded pixels were compared
against the original local TIFFs without overwriting them. Original TIFF content
hashes are unchanged. Strict band order/units, source-year/date/count/version,
CRS/affine/dimensions/bounds, per-band masks/nodata, QA counts and coverage passed.
This completed the producer prerequisites; it does not prove Navya access.

## Actual new 2015 exports

Producing commit: **3aeee998729eb142cd033dd38e15394f9479c905**.
Project: gis-landcover-bengaluru-515517.
Actual verified root: projects/gis-landcover-bengaluru-515517/assets.

```
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2015
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2015
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2020
projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2020
```

2015 tasks YYVBVLJUHLZRHJZNATKAJPSS (stack) and VIYHMUJ5PQPFIRA6GJEZDYXO (QA)
were tracked to COMPLETED, then both resulting assets and TIFFs were reopened.
Only these two pilot export tasks were newly submitted by this phase. No 2020
replacement, all-five-year/full-study task, or environmental raster export ran.

Actual TIFFs are in
`/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/pilot/v2/`:
stack_2015.tif, qa_2015.tif, stack_2020.tif, qa_2020.tif.
They are ignored by Git. Year-specific checksums/run/tasks/reopen records are in
`results/prep/phase2/2015/` and `2020/`.

## Spatial and seasonal compatibility

Both assets and all TIFFs pass EPSG:32643, **400 columns × 500 rows**, and every
Earth Engine affine coefficient: **[30,0,785640,0,-30,1430340]**.
Bounds in metres, west/south/east/north:
**[785640,1415340,797640,1430340]**.
GDAL coefficient order instead is [785640,30,0,1430340,0,-30].
The pilot stays at full-grid column 300/row 100, zero-based.
Grid ID: DAYAL_32643_30M_BBOX_V1_PILOT_C300_R100_400X500.
AOI remains dayal-bbox-v1 at config/aoi.geojson. All numeric full-grid/pilot/AOI
geometry is unchanged. Only grid.json's informational Parth alignment annotation
was updated after actual asset inspection. No grid/season approval is invented.

The existing decision is January 1 inclusive to April 1 exclusive, Dayal's plan
fallback because no explicit team agreement replacing it was found. Both years
use that same month/day window: [2015-01-01,2015-04-01) and
[2020-01-01,2020-04-01). No year was widened or shifted.

Actual scene inventory (collection_audit.json and root scenes.csv):
- 2015: four T1 L2 scenes in the AOI/window, all L2SP — January 13, January 29,
  February 14, March 18. No additional L2SR scene was present in this query;
  no speculative explanation for absent acquisitions is asserted.
- 2020: six L2SP scenes — January 11/27, February 12/28, March 15/31.

All are Landsat 8 C2 T1 L2SP, WRS 144/51. Product IDs and actual UTC acquisition
timestamps are recorded. The scenes/counts differ; the seasonal contract matches.

## Data, nodata, coverage and distributions

Stack: Float32 [blue,green,red,nir,swir1,swir2,lst_k]; scaled reflectance in bands
1–6, kelvin in band 7; TIFF nodata=-9999. QA: UInt16 [n_opt,n_temp]; zero means
no observations, not nodata. Actual EE unit/order JSON and TIFF descriptions/
unit tags (including QA) passed. No valid -9999 observations are exposed in EE.
TIFF masks agree with per-band nodata and the matching independent QA counts.
All counts are bounded by each year's actual source-scene count.

| Real pilot | Scenes | Per-band valid pixels / eligible | QA range | LST range K |
|---|---:|---|---|---|
| 2015 v2 | 4 | 200,000 / 200,000, 100% | 1–4 | 296.6482–317.1563 |
| 2020 v2 | 6 | 200,000 / 200,000, 100% | 2–6 | 296.9114–318.0758 |

Paired valid coverage is **200,000/200,000 (100%) for every band**, computed
from the separate masks, not forced by intersecting input products in advance.
There are no persistent composite thermal gaps in these pilots. Thermal-gap
preservation is fixture-tested; no real persistent-gap example is invented.
Counts still differ: 2015 n_temp>n_opt at 16 pixels; 2020 at 67. There are 810
2015 pixels with only one valid optical observation, which consumers can review
using QA. No observation-count threshold was silently applied.

`paired_coverage.csv`, `band_distributions.csv` (min/p02/median/p98/max),
`qa_histograms.json` and `quality_flags.json` retain actual results. The manifest
aggregate is all seven stack bands jointly valid / eligible pilot centers,
equivalent to both QA counts>0; individual band coverage remains in coverage.csv.

Both years expose fractional EE mask weight 0.9647058845 on 1,000 edge pixels
per band and weight 1 on 199,000 pixels. All positive weights are valid;
all-pixel binary validity versus QA has zero disagreements. Coverage uses
unweighted pixel-center counts; TIFF validity is binary. Later weighted EE
statistics can weight those edge pixels fractionally and must state the choice.
The unchanged 1 m export-polygon inset preserves all intended pixel centers.

Quality flags, not silent repairs:
- 2015 has 29 negative blue pixels; 2020 has 44. QA-valid scaled negatives are
  retained, consistent with the agreed preprocessing rules.
- One 2015 SWIR2 value is 1.0163525 (pilot row 379/column 192, n_opt=n_temp=2);
  all other 2015 bands and all 2020 optical values are below 1. The 2015 SWIR2
  p98 is 0.33009. This isolated tail is flagged for interpretation, not clipped.
  Its physical cause has not been established.

USGS documents possible negative and above-one SR values and C2 atmospheric
correction issues; this supports retaining/reporting anomalies without inventing
an explanation for this specific pixel:
[USGS FAQ](https://www.usgs.gov/faqs/why-are-negative-values-observed-over-water-some-landsat-surface-reflectance-products?items_per_page=6&page=1),
[C2 known issues](https://www.usgs.gov/landsat-missions/landsat-collection-2-known-issues).

## Samples, source scaling and consumer smoke

42 actual values (seven bands × three candidates × two years) agree between EE
and TIFFs. Per-year samples.csv and the provenance-tagged root samples.csv retain
all values. Candidate coordinates are not independent ground truth.

| Candidate context | 2015 lst_k | 2020 lst_k | Limitation |
|---|---:|---:|---|
| AC002 industrial/roof | 310.7407 | 314.3228 | mixed 30 m industrial/vegetation pixel |
| AC007 vegetation/industrial | 310.5903 | 307.2936 | mixed context, not a pure reference class |
| AC023 Bellandur lake | 299.9022 | 298.8904 | 2015 seasonal NIR response is much stronger |

The real 2015 RGB/LST/QA preview was rendered and visually inspected alongside
the earlier 2020 preview. The AC023 2015 seasonal median has NIR≈0.15014 and
red≈0.02681, so it must not be described as pure open water throughout the season.
The first 2015 source scene at this point has QA water bit set, excluded bits
clear, and valid low-NIR water-like reflectance. No speculative ecological cause
or new ground-truth label is assigned. Site interpretation remains a limitation.

Real raw DN checks also passed. In 2015's first source scene at AC002,
SR_B2=8967 gives reflectance 0.0465925 and ST_B10=45533 gives 304.63270466 K.
The AC023 QA water bit is set and its optical/temperature values remain valid.
All fourteen per-year optical/thermal scale checks passed at the two source
sites; actual source IDs/raw DN/QA/results are in per-year source_sample.json.
These single-acquisition temperatures are distinct from seasonal medians.

Navya's code was unavailable. A clearly labelled **Dayal read-only smoke check**
loads the actual required bands, calculates tiny NDVI and Celsius samples and
compares them with local TIFF calculations, without exporting any environmental
output. Both years passed at all three sites. At AC002:
- 2015 smoke NDVI≈0.347537, Celsius≈37.590692.
- 2020 smoke NDVI≈0.250249, Celsius≈41.172784.

Direct arithmetic preserves QA-valid negative reflectance; zero denominators are
masked and optical/thermal validity stays separate. This is not Navya's full
module/statistics, and its successful run under Dayal does not prove her access.
See per-year consumer_smoke.json and gee/prep/check_consumer.js.
[Official normalizedDifference masking behavior](https://developers.google.com/earth-engine/apidocs/ee-image-normalizeddifference).

## Tests and reproducibility

The meaningful Phase 1 tests were reused: mapping/scales, fill before scaling,
QA_PIXEL bits 0–5, QA_RADSAT, water retention, independent counts/masks, thermal
gaps, empty/overflow collections, nodata/masks, unit/type contracts, exact grids,
corruption rejection, export-edge behavior and official-client graph construction.
New tests cover only missing/new behavior: 2015 date/ID/filename routing,
unchanged month/day contract, unsupported-year/full-region rejection, optical
smoke survival under missing thermal/negative reflectance, zero-sum behavior,
lossless evidence upserts and rejection of incorrect QA units.

Synthetic fixtures remain under tests/prep and pytest temp directories. Real
results are only from reopened products and actual source/sample queries.
Final suite: **60 passed** (29 Dayal, 31 existing); tests/logs are in tests.txt; Node syntax/scalar/year-selection checks,
Python compilation and whitespace checks passed. Producing commits and verifier/
comparison source hashes are in code_provenance.json. The original cloud-validation
verifier hash is retained separately from the reproducible verifier hash after
a checksum-emission correction: per-year checksums now contain exactly that
year's stack and QA, while scientific validation predicates are unchanged. Reproducible commands:
gee/prep/README.md and docs/phase2_handoff.md.

Root scenes.csv, coverage.csv and samples.csv preserve existing records, add
explicit year/scope/version/producing-commit context and include the new 2015
records. Rejected 2020 v1 and all existing pending final manifest rows remain.
Manifest status=ready is producer readiness after reopening. Separate
consumer_access.json records keep Navya access and acceptance pending, per the
explicit Phase 2 instruction. No consumer acceptance is inferred from readiness.

## Current Parth compatibility and remaining coordination

Current task destinations exposed actual
projects/gis-landcover-bengaluru-515517/assets/final/aligned_v2/lulc_2015 and
lulc_2020. They were reopened read-only. Both have CRS EPSG:32643, full affine
[30,0,776640,0,-30,1433340], width=1099, height=1119 and derived bounds
[776640,1399770,809610,1433340]. Pilot c300/r100 400×500 fits at integer offsets.
This verifies lattice and pilot-window alignment. Dayal's padded full extent is
1100×1120; full extents are not claimed identical. EE uint8 precision was observed;
Parth GeoTIFF nodata was not inspected. Earlier final/v1 paths were inaccessible;
current conclusions use the actual aligned_v2 IDs from task records.

No season/source properties are encoded in those Parth assets. Original repo
code uses Jan–April, so combined class/temperature temporal interpretation still
needs actual map-source provenance. No Parth labels, classifiers, maps, metrics
or manifest were changed, and no Parth automation/retraining was run.

Navya should run the supplied consumer check using her own account and return
its actual data-read output; her account has not been repeatedly requested.
Pulkit still needs to agree full-grid cell numbering, 10×10 source-pixel/300 m
alignment and the valid-coverage denominator. Recommend eligible in-AOI pixels
per the written plan; screenshot uses full-cell area. No agreement or approval
is invented. No external messages were sent.
