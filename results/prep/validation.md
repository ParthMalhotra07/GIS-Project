> Historical Phase 1 record. Current Phase 2 producer readiness, two-year evidence and separate pending consumer checks are documented in results/prep/phase2/validation.md. Root scene/coverage/sample tables now include both years with explicit provenance columns.

# Phase 1 real validation — 2026-11-26

**Real v2 delivery validated; consumer access pending.**
Producer access, exports, reopening and all independent checks are complete.
Navya's account/read result is not confirmed; v2 rows are not marked ready.
Phase 1's complete downstream-access success condition is therefore still pending.

## Real inputs, producing code and outputs

- Project/root: gis-landcover-bengaluru-515517 /
  projects/gis-landcover-bengaluru-515517/assets.
- Producing commit: 87c1101fa9f95ca4727e604bd8530c54e0e77a0f.
- Source: LANDSAT/LC08/C02/T1_L2, L2SP, [2020-01-01,2020-04-01).
  Six WRS 144/51 acquisitions: January 11/27, February 12/28, March 15/31.
  Actual product IDs/timestamps: scenes.csv.
- Actual v2 assets: .../assets/pilot/v2/stack_2020 and qa_2020;
  exact complete IDs and task IDs in run.json.
- Tasks EKDMMEXGFPB3CJ5XJT5PLBDZ (stack) and XXVLFMTEFBG6MZWDG64MSZAX (QA)
  completed. Task completion was followed by asset and TIFF reopening.
- Actual local files: GIS_DATA_DIR/pilot/v2/stack_2020.tif and qa_2020.tif.
  Exact absolute paths are in manifests/dayal.csv and validation_real.json;
  content hashes in checksums.json. TIFFs are excluded from Git.
- Verifier source hash and validation-write timestamp: provenance.json.

## Exact reopening checks passed

Both products have EPSG:32643, width=400, height=500, transform in EE order
[30,0,785640,0,-30,1430340] and bounds W,S,E,N
[785640,1415340,797640,1430340]. All six coefficients and dimensions were checked
on every EE band and each TIFF; local bounds were read directly.
Full-grid offsets remain column 300/row 100, zero-based; grid_id is
DAYAL_32643_30M_BBOX_V1_PILOT_C300_R100_400X500.

Stack bands: blue,green,red,nir,swir1,swir2,lst_k; Float32; TIFF nodata=-9999;
reflectance for first six, kelvin for last. QA: n_opt,n_temp; UInt16; no nodata
flag, zero means no observations. EE ordered-unit JSON, TIFF band descriptions
and unit tags were checked. No valid -9999 observations are exposed in EE.
TIFF masks agree with nodata and the corresponding QA count>0 at every pixel.

Eligible denominator: 200,000 in-AOI pixel centers on this exact pilot grid.
Every stack band and both nonzero-count QA bands have 200,000/200,000 valid
pixels (100%). Aggregate manifest valid_fraction is all seven bands jointly
valid / eligible pixels, also 1.0. Per-band measurements are in coverage.csv.
These are real reopened-product results, not inferred from eligibility alone.

Both observation counts range from 2–6 and never exceed the six source scenes.
n_temp exceeds n_opt at 67 pixels; the independent groups are not conflated.
No persistent composite thermal gaps occur in this pilot. Preservation of optical
validity under missing thermal observations is fixture-tested, not presented as
an observed persistent real gap.

Temperature range is 296.911407–318.075775 K (median 307.481628 K).
Other observed band ranges and complete QA histograms: raster_statistics.json.
Negative QA-valid optical reflectance is retained (blue minimum -0.05436).

## Representative samples and visual inspection

Twenty-one actual values (seven bands × three declared locations) match between
EE and TIFFs within float precision; samples.csv records every value and count.

| Candidate | Red | NIR | SWIR1 | lst_k (K) | n_opt / n_temp |
|---|---:|---:|---:|---:|---:|
| AC002, roof/industrial context | 0.097715 | 0.162945 | 0.220475 | 314.322784 | 5 / 5 |
| AC007, mixed vegetation/industrial context | 0.087334 | 0.229467 | 0.220764 | 307.293640 | 6 / 6 |
| AC023, Bellandur lake context | 0.087458 | 0.037380 | 0.019367 | 298.890442 | 5 / 5 |

The RGB, LST and QA preview was rendered from real reopened TIFFs and visually
inspected. Sites appear in the declared spatial contexts; the lake is cooler and
low in NIR/SWIR. Industrial/vegetation sites are mixed 30 m pixels. These are
repository-listed review candidates, not newly established ground truth or
teammate approval. See pilot_2020_preview.png and config/pilot_samples.csv.

Real first-scene DN/QA cross-check: source_sample.json, product
LC08_L2SP_144051_20200111_20200823_02_T1. Fourteen scaling comparisons passed:
- AC002 SR_B2=8625 → 0.0371875 reflectance; ST_B10=45145 → 303.3065129 K.
- AC023 SR_B2=9066 → 0.049315 reflectance; ST_B10=43442 → 297.48562484 K.
The AC023 source QA_PIXEL water bit is set, excluded bits 0–5 are clear and
QA_RADSAT=0; its optical/temperature values remain valid. Thus valid-water
retention and known-DN scaling are also demonstrated on real source pixels.
These single-acquisition temperatures differ from the seasonal median samples.

## Failed checks preserved and corrected

1. A pre-submission attempt tried to reload EE short scene indexes as global
   asset IDs. It failed before task submission. Metadata is now retained directly
   from filtered collection images; export_attempts.json records this correction.
2. v1 tasks completed but reopening found 401 columns, xOrigin=785610, versus
   required 400 columns, xOrigin=785640. List-valued units/order properties were
   omitted. v1 was rejected, not overwritten or advertised as usable. Full actual
   metadata/tasks are in rejected/v1/; manifest v1 rows say validation_failed.
3. v2 uses a 1 m projected edge inset, keeping all 200,000 intended pixel centers,
   and scalar JSON units/order. The required grid was unchanged; its actual
   metadata and TIFF checks passed. No grid test was relaxed to fit v1.
4. An EE comparison incorrectly equated every positive mask weight to 1.
   Actual histograms show 1,000 edge pixels per band with weight 0.9647058845 and
   199,000 with weight 1. Real binary mask>0 validity has **zero** disagreements
   with QA at all pixels. The corrected check tests valid versus missing data,
   still rejects zero masks with positive QA, and uses unweighted pixel-center
   counts. Diagnostics and histograms are saved in mask_diagnostics.json and
   validation_real.json; synthetic regression covers positive fractions and zero.

EE weighted statistics can still fractionally weight those edge pixels. This is
recorded as a consumer limitation, not hidden or labelled nodata. TIFF validity
is binary. Consumers must explicitly state weighting for area/summary statistics.

## Fixture and API construction evidence

Final test log: tests.txt — **53 passed** (22 Dayal, 31 existing).
The suite exercises actual Python and JS mask/scale
functions with clearly synthetic observations, including all excluded QA bits,
water, fill, saturation, thermal gaps, independent counts and median, empty/overflow
collections, band mapping/units, exact grids and intentional corruption rejection.
The official EE client algorithm registry is used with mocked transport to test
expression construction and exact export reprojection; this is not labelled a
real EE computation. Tests also preserve existing final/unrelated manifest rows,
check virtual-root access does not invent consumer permission, and prove the 1 m
inset includes every intended pixel center. Fixture rasters remain in pytest temp
folders; no fixture numbers appear in real coverage or source tables.

Reproduce: gee/prep/README.md. Actual commands include pytest tests/, node syntax
and scalar tests, compileall, pilot monitor/verify, probe_source, and preview.
Environment versions are in environment.txt. Whitespace checks passed.
A final local audit independently matched both TIFF SHA256 hashes, the verifier
source hash, preserved original final manifest rows, v1/v2 status separation,
21 actual samples and zero binary validity disagreements.

## Access, compatibility and remaining human check

OAuth and producer project use now work; real asset exports prove working asset
storage. Root listing succeeded. Owner reports write access for Dayal and read
access for Navya/Pulkit. The virtual /assets root has no asset ACL, explicit
folder/output ACLs do not enumerate inherited readers, and this account cannot
inspect project IAM (Console missing getIamPolicy; API service disabled). No
Navya/Pulkit permission or acceptance is invented from the producer's access.

Per the user's instruction, status is consumer_access_pending. Navya should run
gee/prep/check_consumer.js using her account and return the actual pixel-read
result. docs/navya_pilot_handoff.md supplies exact IDs, transform and instructions.
No external teammate messages have been sent.

Parth compatibility remains unverified: no accessible real LULC export was found
in EE or the authorized Drive lookup (parth_drive_probe.json). His completed
Drive task record was not substituted for raster reopening. His January–April
window also differs from this pilot. No Parth code, labels, models, maps, metrics
or manifest were changed or executed.

Pulkit still needs to agree 10×10 pixel/300 m cell alignment, full-grid cell IDs
and coverage denominator. Recommend eligible in-AOI pixel centers per written
plan; the screenshot's full-cell denominator differs. No team grid/season/cell
agreement or acceptance is claimed. These are recorded coordination gaps, not
reasons to withhold the independently validated real pilot.
