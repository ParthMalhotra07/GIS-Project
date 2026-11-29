# Dayal shared data contract v2

Assignment supplied by Dayal on 2026-11-29. Baseline and fetched main:
`68c989a`. Branch: `fix/dayal-shared-data-contract`. Delivery is branch-only,
following Dayal's latest instruction. Main must not be merged or pushed.

## Ownership and preserved evidence

Dayal owns the grid, AOI pixel-count/mask contract, source sensors and season,
QA and versioned source exports. No Parth classification code, QA, labels,
manifest or outputs, Pulkit consumer analyses, Navya code, existing results,
or AOI/class definitions are modified. `audit_before.json` records the clean
baseline, 484 historical artifact hashes and 24 real local TIFF hashes/headers.

## Current contract

The unchanged AOI is the accepted 77.55–77.85 E, 12.65–12.95 N rectangle.
EPSG:32643, 30 m, 1100 × 1120, affine `[30,0,776640,0,-30,1433340]`.
January 1 inclusive to May 1 exclusive; never silently widen for poor coverage.
L5 in 2005/2010, L8 in 2015/2020, L8+L9 in 2025, plus separate 2025
L8-only and L9-only source comparisons. All use Collection 2 Tier 1 L2SP.
Sensor bands, scaling, QA masks and limitations are in `config/grid.json`.

There are 1,202,707 eligible source pixel centres and 12,211 nonempty 300 m
cells; 399 cells have fewer than 100 eligible centres (minimum: 3). These counts
match **`analysis/change/cells.gpkg`, layer `cells`**, exactly. This comparison
does not reconcile Navya's `results/thermal/cell_stats_*.csv` tables. Each of
those five tables totals **1,202,711**, with **46 differing cells per year**.
The denominator-cause requirement is now **demonstrated and corrected at the
shared-contract layer**; see the [controlled investigation](reconciliation_v2/README.md).
The earlier [direct comparison](reconciliation_v1/README.md) is preserved as
historical evidence. Its incomplete causal conclusion is superseded by v2.

A polygon made from four projected corners totals 1,202,708 and disagrees at
277 pixels with the accepted mask; it is an approximation of curved geographic edges.
That diagnostic does **not** establish the cause of Navya's 1,202,711 count.
`mask_reconciliation.json` and `projected_edge_differences.csv` document this
without changing the accepted AOI. Use inverse-WGS84 centre inclusion.

The v2 QA product adds `eligible` to `n_opt,n_temp`, with zero meaningful,
no file nodata, and EE masks outside the AOI. The stack schema remains seven
float32 bands with reflectance/K units and per-band -9999 GeoTIFF nodata.
Read QA bands by name. Optical and thermal masks/counts are independent;
class validity comes separately from the class producer, using class codes 1..4.

Annual class fractions divide by that year's valid class pixels. A period uses
common required valid pixels across both endpoints. Historical hotspot coverage
stays 50%; new matched-period primary is 80%, sensitivity 50%/90%. The helpers
in `gee/prep/shared_contract.py` implement these rules without modifying consumers.

## Release and handoff gates

`scene_summary.csv` records actual acquisition ranges and counts per month.
The primary scene counts are 10 (2005), 7 (2010), 8 (2015), 8 (2020), and
24 (2025: 12 L8 + 12 L9). Both 2025 sensor-only variants contain 12 scenes.
The 2010 returned L2SP collection has **no April scenes**; its last acquisition
is March 29. The configured window remains January 1–May 1, without widening.
Spatial pixel coverage does not establish equivalent temporal sampling.

`annual_source_cell_coverage.csv` supplies the optical, thermal and joint valid
pixel counts per eligible cell. `period_source_coverage.csv` reports source-only
common coverage at 50%/80%/90% for adjacent periods and 2005–2025. These are
source QA inputs; class-dependent comparisons remain `not_evaluated` until the
class producer supplies compatible v2 maps and explicit class-valid masks.
`sensitivity_2025.csv` compares each single-sensor export to combined primary
on common valid support per band. It is a source sensitivity check.
Differences combine sensor and acquisition-date sampling effects; they do not
isolate sensor bias.

Validation code is committed separately from the producing source commit
`af31de4c27a9d521ec47ca04b4d5f7f16469209e`, retained in every export record.
The full regression suite passes **141 tests** (five warnings in historical
degenerate/disconnected hotspot fixtures); **11 current-workflow tests** also
pass in an isolated environment where rasterio is absent. Console logs are
`tests_full.txt` and `tests_isolated.txt`.
The denominator/evidence follow-up passes [148 full-suite tests](reconciliation_v1/tests_full.txt)
with the same five historical warnings and [18 isolated tests](reconciliation_v1/tests_isolated.txt).
The original source-release logs above remain preserved.

## Completed denominator investigation

The full-lattice legacy EE reduction reproduces every count in all five
Navya tables. Exact default-geodesic centre membership accounts for 40 cells
(net +4; absolute 224); vector-region intersection/reprojection/rasterization
adds eight one-pixel cell differences (net 0). Their overlap yields the
observed 46 cells and absolute difference 230. Direct containment controls
at all 4,600 discrepant-cell centres separate the two effects. Twenty-two
one-factor experiments cover geometry, tolerance, projection, mask, reducer,
nominal scale and full-cell aggregation. No four pixels were arbitrarily
dropped, and the producer's canonical method was not changed.

The corrected `gee.prep.eligibility` helper uses the accepted binary mask
and full aligned cells. Its EE result matches all 12,320 canonical counts:
**1,202,707 before/after producer; 1,202,711 → 1,202,707 legacy path**, with
46 → 0 cell discrepancies. See [all cell evidence](reconciliation_v2/cell_diagnostic.csv),
[controlled results](reconciliation_v2/experiment_summary.csv), and the
[precise Pulkit/Navya proposal](reconciliation_v2/PULKIT_HANDOFF.md).

Latest inspected main is `16dd549`, consumer branch `cd8f26b`, and Parth
branch initially `9383290` and finally `f37ebcc` (handoff-only update);
[exact refs/hashes](reconciliation_v2/branch_audit.json)
are recorded. The latest merged Pulkit lattice already matches canonical
pixel-for-pixel. No Pulkit or Parth owned modules were edited. The old Navya
statistics still require an owner rerun on corrected numerator and denominator
support; they have not been relabelled or rewritten. This adoption work is
separate from the now demonstrated root cause and corrected shared helper.

Canonical-helper/investigation source commit: `8c1e09a` (plus later metadata
linking/CLI updates); the 14 imagery products retain their original producing
commit `af31de4`. Current tests and export reopening evidence are under
[`reconciliation_v2`](reconciliation_v2/README.md), with full producing and
verification hashes in its provenance and reopening records.

All **14 real source products** are exported and producer-verified: stack/QA
pairs for five primary years and the two 2025 sensor sensitivities. Every EE
asset was reopened for provenance, exact CRS/affine/dimensions, band names,
units and dtype. Every downloaded pixel was checked against the independent
observation-count bands and the accepted AOI mask. Every local GeoTIFF was
reopened for exact pixel equality, grid, units, dtype and nodata. This ran in
the isolated environment without rasterio. `real_release_log.txt`, the seven
per-run `validation_real.json` records, and `completion.json` hold the evidence.

Use the [source manifest](../../../manifests/dayal_shared_contract_v2.csv) for
the 14 asset IDs, relative file paths, producing commits and file checksums.
It now also provides per-sensor scene counts, optical/thermal/joint valid
fractions, and repository-relative `run_metadata_path`, `scene_inventory_path`,
`scene_summary_path`, `coverage_evidence_path`, and `producer_validation_path`.
The linked per-run scene inventory contains actual product IDs and UTC dates.
Filter the shared [scene summary](scene_summary.csv) and [coverage](coverage.csv)
by the manifest row's `year` and `variant`; [all scene rows](scenes.csv) also
carry those keys. No raster export or pixel checksum changed in this update.
Asset root:
`projects/gis-landcover-bengaluru-515517/assets/final/shared_contract_v2/`.
Files are under `GIS_DATA_DIR/final/shared_contract_v2/{variant}/`.
All primary optical and thermal coverages exceed 99.99%; tiny missing areas
remain recorded rather than filled or corrected. This does not resolve the
2010 temporal gap or replace independent reference validation.

`preservation_check.json` confirms that all 484 historical tracked artifacts
and all 24 pre-existing real TIFFs retain their original hashes; all 14 new
private TIFFs are Git-ignored. AOI and class definitions are byte-for-byte
unchanged. No historical outputs or the original Dayal manifest were replaced.

Parth must consume the v2 contract, regenerate compatible classifications and
metadata, and rerun his QA. Navya must derive her next outputs from v2 sources,
retaining independent thermal gaps. Pulkit must rerun dependent matched-period
comparisons and thresholds after those compatible products exist. Existing
published analyses describe historical inputs; none are silently relabelled v2.
The frozen `gee/prep/legacy_grid_v1.json` preserves the historical Jan–Mar
pilot/final reproduction path while current `config/grid.json` governs v2.
Navya must also rerun eligible and joint-valid counts on the accepted mask;
replacing only the denominator column would leave statistics on mismatched
pixel support. No historical thermal tables are corrected by this branch.

Consumer access under teammates' accounts remains `not_evaluated`. Independent
dated reference validation remains `not_evaluated`; Landsat-derived development
labels are not independent truth. Producer source QA cannot establish independent
classification accuracy or downstream scientific conclusions.

No credentials or private rasters belong in Git. New private TIFFs go under
ignored `GIS_DATA_DIR/final/shared_contract_v2/`; evidence goes in this directory,
and a separate `manifests/dayal_shared_contract_v2.csv` records validated exports.
See `gee/prep/README.md` for Python API commands and the Windows environment.

The completed follow-up passes **153 full-suite tests** and **23 isolated
checks** without rasterio. All **14 assets/GeoTIFFs** were reopened: every QA
pixel and all cell counts match, with **32,200 remotely sampled stack
locations** checked in the 46 discrepant cells. [Evidence](reconciliation_v2/export_reopening.json).

Final controlled-investigation/table/test producing commit: `7b14feb983ff7c158ff9e2800988f769e821a2df`.
The imagery producing commit stays unchanged. Native Windows execution was
not observed; isolated checks ran on macOS with rasterio absent.
