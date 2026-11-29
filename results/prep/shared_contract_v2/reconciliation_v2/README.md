# Eligible-pixel denominator: demonstrated root cause and corrected rule

This version supersedes the incomplete causal conclusion in `reconciliation_v1`.
It preserves that historical investigation and all source/thermal exports.
Raw records from the initial, incomplete three-case probe are retained under
[`preliminary`](preliminary/README.md); their old status fields are superseded
by the current [demonstrated result](root_cause.json).

## Finding

The producer's canonical denominator is correct: **1,202,707** eligible centres,
partitioned into **12,211 nonempty cells** in a **12,320-cell** aligned lattice.
Neither the confirmed AOI nor any numeric grid setting changes.

The archived Navya path substitutes a different eligibility implementation:
default **geodesic** AOI edges, followed by vector cell/AOI intersection and
Earth Engine's vector-region rasterization during reduction. The accepted
AOI uses constant longitude/latitude edges and an explicit pixel-centre
predicate. These methods have different numerical membership at the boundary.

Two measured effects exactly account for the archived discrepancy:

| Comparison, same source grid and cell IDs | Cells affected | Signed count change | Absolute cell change |
|---|---:|---:|---:|
| Constant-latitude centre predicate → exact geodesic centre predicate | 40 | +4 | 224 |
| Exact geodesic centre predicate → legacy vector-region reduction | 8 | 0 | 8 |
| Combined producer → archived Navya | 46 | +4 | 230 |

Two cells occur in both components (`r111_c021`, `r111_c079`), with partial
cancellation; absolute differences therefore do not simply add to 232.
The eight one-pixel vector-region differences are `r017_c108`, `r063_c109`,
`r079_c000`, `r081_c109`, `r099_c001`, `r109_c001`, `r111_c021`, `r111_c079`.
The [cell diagnostic](cell_diagnostic.csv) gives all 46 cells, grid IDs,
global source windows, UTM bounds, both counts, signed/absolute differences,
and each component. The [annual diagnostic](annual_cell_diagnostic.csv)
reproduces every value in all five original tables.

This attributes the residual at the public EE operation level: vector
intersection/reprojection/rasterization versus direct point containment.
It does not claim an undocumented backend rounding or quantization algorithm.

## Exact refs and implementations inspected

After authenticated fetch, inspected:

| Ref | Exact commit |
|---|---|
| Starting Dayal feature branch | `735e4999aa0f91c87c61232025111f011112a321` |
| `origin/main` (includes merged consumer implementation) | `16dd54977880d576654f112d8592a29b45c08882` |
| `origin/fix/pulkit-integration-qa` | `cd8f26b5ab851341c00fb3563a18d4cff6d6c7b3` |
| `origin/feat/navya-five-year-stats` | `7bb924879a360ca40c6ddf93f7a3f1a9ef2ba1c4` |
| `origin/parth/lulc-v2-audit` (initial inspection) | `93832904e66cdcf01f5949981c98c07e2ac32273` |
| `origin/parth/lulc-v2-audit` (final fetch) | `f37ebccf68d6bf8f18f3678709f7fd384875a6be` |
| `origin/feat/gis-decision-support-upgrade` | `fefb5a4a2fbffa31b3fab3469605074cb16448f0` |
| Corrected helper first introduced | `8c1e09a` (full hash in [provenance](provenance.json)) |
| Final controlled-investigation / test producing code | `7b14feb983ff7c158ff9e2800988f769e821a2df` |
| Existing v2 source-image producing commit | `af31de4c27a9d521ec47ca04b4d5f7f16469209e` |

[branch_audit.json](branch_audit.json) records all remote refs and relevant
source-file hashes; [inspected_sources](inspected_sources) preserves the
actual inspected source snapshots. Navya's `stats.py`, AOI GeoJSON, and
original thermal tables are unchanged across the relevant branches/main.
The final Parth diff adds only his v8 consumer handoff; denominator/source/grid
files are unchanged. The starting checkout was clean. Main and teammates'
branches were not edited.

### Producer: exact rectangular pixel-centre predicate

`gee/prep/shared_contract.py` inverse-projects `(x0 + 30*(col+.5),
y0 - 30*(row+.5))` from EPSG:32643 to WGS84 with `always_xy=True`.
Eligibility is `77.55 <= lon <= 77.85` and `12.65 <= lat <= 12.95`.
All six source affine coefficients are fixed: `[30,0,776640,0,-30,1433340]`;
dimensions are 1100 × 1120. `ee_eligible` evaluates `pixelLonLat` on that
same projection and affine, then applies the same binary comparisons.
No geometry clip, buffer, rounded coordinates, or intermediate 1 m raster
is used. Optical/thermal/class validity never changes eligibility.

NumPy groups consecutive integer 10 × 10 source windows and sums Boolean
membership. Zero-eligible cells are retained in the full-lattice diagnostic
and excluded from statistics. The source QA asset's `eligible` band is this
binary predicate, masked outside the AOI; the local QA file uses explicit
0/1 eligibility and preserves zero observation counts as meaningful values.
The existing source stack/QA exports already use the canonical mask.

### Archived Navya: vector geometry becomes a second inclusion test

`gee/thermal/stats.py::_load_aoi` calls
`ee.FeatureCollection(geojson).geometry()` without specifying planar edges.
Its `_server_cells` fallback constructs 112 × 110 full UTM squares with
300 m sides and stable `rNNN_cNNN` IDs. `_real_cell_stats` then:

1. Reprojects a constant-one image to the exact source affine, clips it
   to that AOI and unmasks missing values to zero.
2. Separately forms joint environmental validity from all four band masks.
   That joint mask does not alter the independent eligibility band.
3. Replaces every full square with `cell.geometry().intersection(aoi, 1)`.
   The `1` is a **1 metre reprojection error tolerance**, not a 1 m raster.
   Without an explicit intersection projection, EE uses its spherical system.
4. Applies combined mean/sum reducers, `.unweighted()`, at the exact 30 m
   CRS/affine (`tileScale=4`). Thus the vector region is another inclusion
   test in addition to the clipped image mask.
5. Downloads sums to CSV; pandas fills null/empty sums with zero and casts
   them to integers. The measured unweighted sums are already integral:
   this cast does not create the four-pixel net difference. No 300 m image
   downsampling occurs; 300 m is the vector square size.

The real 12,320-row tables total 1,202,711, with 46 cell differences in
every year. The exact legacy expression reproduces **every cell**, not just
that total. Historical table IDs are joined directly; no row-order inference
or remapping occurs.

### Current merged Pulkit consumer: already canonical

At the inspected main/consumer commits, `analysis/change/grid.py` independently
inverse-projects all centres and applies the same rectangle predicate.
`integration_qa.lattice` sums integer 10 × 10 windows; its reconciliation
guard can reject any cell mismatch. Executing the inspected merged grid
function gives the exact producer Boolean array and all 12,320 published
lattice counts: [latest_consumer_alignment.json](latest_consumer_alignment.json).
The archived Navya table mismatch is separately recorded in that consumer.
This branch changes no Pulkit or Parth owned modules.

## Controlled evidence

[experiment_summary.csv](experiment_summary.csv) and the 22 full-lattice
[case records](cases) contain raw values and actual results.
Every case points to its parent, names its one changed factor, and retains
the [serialized EE graph](graphs). The summarizer asserts that exactly one
configured factor changes in each parent/child comparison.

Key controls:

| Change from its stated parent | Actual total | Cells different from canonical | Finding |
|---|---:|---:|---|
| Original legacy path | 1,202,711 | 46 | Reproduces all five tables |
| Only default AOI → explicit planar AOI | 1,202,706 | 21 | Necessary edge correction; insufficient alone |
| Only legacy clip mask → constant one | 1,202,711 | 46 | Clip mask does not cause the archived pattern |
| Only combined mean/sum → sum | 1,202,711 | 46 | Reducer combination does not cause it |
| Only 1 m → 0.001 m default intersection tolerance | 1,202,711 | 46 | Tolerance tightening alone does not fix legacy |
| Planar path, only 1 m → 0.001 m tolerance | 1,202,706 | 7 | Intersection approximation changes cell membership |
| Only legacy intersection projection → EPSG:32643 | 1,202,707 | 63 | Matching the total can still be wrong in many cells |
| Only exact affine → `scale=30` | 1,202,714 | 42 | Vector-reduction specification changes; see controls below |
| Only unweighted → weighted reducer | 1,202,453 | 387 | Different quantity; not the canonical centre count |
| Canonical binary mask, keep legacy clipped regions | 1,202,594 | 22 | Binary mask alone still loses eligible centres |
| Same binary mask, only use full aligned cells | 1,202,707 | 0 | Corrected aggregation |
| Constant-one image on full aligned cells | 1,232,000 | 508 | Every square has exactly 100; lattice grouping is sound |

Two additional one-factor projection controls retain the correct result:
`constant_full_scale` gives exactly 100 per cell, and `binary_scale` matches
every canonical count. [projection_metadata.json](projection_metadata.json)
records the actual transforms: exact `[30,0,776640,0,-30,1433340]` versus
nominal `[30,0,0,0,30,0]`. The origins differ by integer source pixels and
the infinite centre lattice is the same, with opposite row orientation.
Thus the legacy `scale=30` change demonstrates a vector-reduction numerical
path difference, not an actual centre-lattice displacement. The fixed export
transform remains mandatory.

The [point control](point_membership.csv) evaluates all 4,600 centres of the
46 discrepant cells with EE geometry containment. Explicit planar containment
matches every canonical point. Default containment matches the analytic
great-circle edge predicate, which independently yields a full-lattice
total of 1,202,711 in 40 different cells. The
[intersection point control](intersection_point_membership.csv) shows that
the default 1 m vector intersection preserves direct point membership at
all these points; nevertheless its raster reduction differs in eight cells.
That is direct evidence for the vector-region rasterization residual, rather
than another AOI boundary choice. The planar intersection control also
shows that finite intersection tolerance can alter points near edges.

Strict versus inclusive comparisons return the same real mask: no source
centre falls exactly on the confirmed AOI boundary. Boundary equality is
therefore not the mechanism. EE versus pyproj coordinates, exported masks,
and counts are checked in the export reopening step. A straight polygon
through four UTM-projected corners (1,202,708; 277 pixel differences) remains
an invalid substitute for the accepted geographic centre rule; it does not
explain the archived 1,202,711 count.

## Corrected contract and owner handoff

Use `gee.prep.eligibility.denominator_cells` for EE denominators and
`environmental_cells` for a proposed producer-owned adapter. Both use the
explicit canonical mask and full aligned squares, with the exact affine.
Never intersect a reduction cell with the vector AOI or clip the numerical
eligibility band. Never resample the Boolean mask to 300 m before counting.
The [corrected table](corrected_cell_eligibility.csv) includes all 12,320
cells, with 1,202,707 eligible pixels and zero mismatches. The
[before/after table](before_after_by_year.csv) applies this same verified
static denominator to every year; it does not claim to regenerate old means.

[PULKIT_HANDOFF.md](PULKIT_HANDOFF.md) gives the exact proposed Navya-path
replacement. Pulkit's current canonical grid requires no count correction.
Navya/consumer owners must rerun numerator masks and statistics on the same
support before adopting the new counts; replacing only a CSV denominator
would preserve measurements on a different support.

The root cause and producer-side correction are demonstrated. Remaining
owner work is adoption/regeneration of archived thermal statistics and the
already separate harmonized environmental/class-dependent releases. Those
scientific reruns are not completed or claimed here. No missing account or
permission blocked these checks; teammate-account access remains untested.

## Reproduction and validation

Use the Windows-compatible `gee/prep/requirements-shared.txt`. Set
`PYTHONIOENCODING=utf-8`; use the EE Python API and an existing authorized
session. This workflow requires no rasterio or `earthengine.exe`.

```text
python -m gee.prep.denominator_investigation
python -m gee.prep.denominator_points
python -m gee.prep.denominator_investigation --summarize
python -m gee.prep.denominator_exports
python -m pytest tests/prep/test_denominator_mechanism.py -q
```

The experiment command preserves existing case records. To rerun every EE
case, supply `--output` pointing to a new sibling version directory with a
copy of the same canonical `cell_eligibility.csv` in its parent; then run
the point controls with `--output` pointing to that same directory. Exact commands, dependencies,
input hashes and producing/verification commits are in [provenance.json](provenance.json).

Official API semantics supporting interpretation:
[geodesic defaults](https://developers.google.com/earth-engine/guides/geometries_planar_geodesic),
[intersection projection/tolerance](https://developers.google.com/earth-engine/apidocs/ee-geometry-intersection),
[weighted reductions](https://developers.google.com/earth-engine/guides/reducers_weighting),
[explicit reduction projection](https://developers.google.com/earth-engine/apidocs/ee-image-reduceregions).
Empirical counts in this report come from the saved project runs, not from
these documentation examples or any synthetic fixture.

The full repository suite passed **153 tests** (the same five historical
hotspot-fixture warnings); **23 tests** passed in the isolated environment
without rasterio. See [tests_full.txt](tests_full.txt) and
[tests_isolated.txt](tests_isolated.txt). The focused real regression rejects
the actual 46-cell pattern and a labelled synthetic compensating-count error.

Export reopening uses the unchanged original v2 source products. Every EE
QA pixel and local QA mask/count is checked; every local stack validity band
is checked against QA counts. The named CRS, six affine coefficients,
dimensions, local nodata/units, producing commit and immutable file checksum
are reopened. All 4,600 discrepant-cell centres per pair are sampled remotely
for stack values, count bands, eligibility and pixel-centre coordinates.
No new raster export is required because the producer masks were already
canonical; the new table export is versioned under this directory and
indexed by `manifests/dayal_denominator_reconciliation_v1.csv`.

The stalled verification read and successful bounded retry are retained in
[export_reopening_log.txt](export_reopening_log.txt) and
[export_reopening_resume_log.txt](export_reopening_resume_log.txt). Previously
completed pairs were checkpointed and rechecked against their private TIFF
checksums before resuming. No account permission was missing.

**Reopening passed:** [export_reopening.json](export_reopening.json) records
14 reopened assets, every QA pixel, all cell counts, and 32,200 remote stack
sample locations. [Reopened discrepant-cell counts](reopened_discrepant_cell_counts.csv)
contain all 46 cells for all seven pairs; each matches producer exactly.
Maximum measured EE/pyproj coordinate difference is `2.077626959362533e-11`
degrees. Local CRS/affine/dimensions/nodata/units and immutable checksums
passed. The corrected helper itself was also evaluated in EE over the full
lattice. No raster or source image was regenerated or modified.

Native Windows execution was not observed; the actual isolated verification
ran on macOS with rasterio absent. No EE account/permission was missing.
Teammate-account reads, owner regeneration of archived thermal statistics,
harmonized downstream environmental/class products, and independent dated
reference validation remain separate adoption/scientific tasks.
