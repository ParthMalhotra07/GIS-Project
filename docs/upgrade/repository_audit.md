# M0 repository audit

Audited main at `68c989accdcc0de7fe2db10d9cc478ba6ae59079` after `git pull --ff-only origin main` from `817b204`. The pre-existing untracked `plan.md` and `Pulkit_Change_Hotspots_and_Integration/` were preserved. The master specification is the supplied 745-line upgrade plan.

## Existing architecture and available evidence

| Area | Verified repository paths and findings |
|---|---|
| Shared geometry | `config/grid.json`, `config/aoi.geojson`, `config/classes.csv`, `analysis/change/grid.py`, `analysis/change/cells.gpkg` and its metadata. EPSG:32643, affine [30, 0, 776640, 0, -30, 1433340], 1100 × 1120. Raster grid DAYAL_32643_30M_BBOX_V1. Analysis grid DAYAL_32643_30M_BBOX_V1_300M_V1 uses 12,211 stable cells. Existing support uses 1,202,707 in-AOI pixel centres. Pilot offsets are column 300 and row 100 with 400 × 500 pixels. |
| Imagery and QA | `gee/prep/`, `manifests/dayal.csv`, `results/prep/phase3/v1/`, `results/prep/phase4/`. Final v1 optical/thermal stacks and separate QA observation counts are declared for 2005, 2010, 2015, 2020 and 2025. Pilot manifests and handoffs cover 2015 and 2020. Dayal's season is January 1 through April 1 exclusive. |
| Classification | `gee/lulc/`, `labels/`, `results/lulc/`, `manifests/parth.csv`. All five aligned_v4 epochs are declared. v2/v3 have earlier incompatibilities. Legend 1 built, 2 vegetation, 3 agriculture/barren, 4 water, 0 nodata. RF/CART/SVM are image classifiers. Each held-out annual RF test has 20 observations and spectral-derived labels. Exact map execution dates remain unverified. |
| Thermal and indices | `gee/thermal/`, `manifests/navya.csv`, `results/thermal/`. Five environmental assets are declared with LST in Celsius and NDVI/NDBI/NDWI. The documented season is January 1 through May 1 exclusive. Navya used Landsat 9 alone in 2025. The existing consumer downloader transfers the LST band only. Legacy cell-index tables carry a joint denominator and differ from canonical masks at the boundary. The producer ratio code excludes zero denominator but permits out-of-range observations. Raw pixels and reflectance are needed for a ratio/root-cause audit. |
| Change and hotspots | `analysis/change/transitions.py`, `hotspots.py`, `synthesis.py`, `results/change/phase2/final/v1/`, `results/change/phase3/final/v1/`, `results/change/phase4/final/v1/`. Existing transitions use paired pixel masks, with a separate fixed all-years support summary. Gi* uses annual Queen weights, upper-tail permutation probabilities and annual BH correction. Existing hotspot rows can only be reused with matching provenance and identifiers. Historical analyses use centre-based areas and retain their original method. |
| Report and tests | `report/integrated/v1/`, `maps/phase4/v1/`, `results/change/phase4/validation.md`, `tests/`, `gee/thermal/tests/`, `tests/prep/test_build_stack.cjs`. Root requirements cover core dependencies. Phase 4 has a separate Python 3.13 release lock. |

The five observation years have tracked manifests, QA and analytical outputs. This checkout has no transferred TIFFs, configured GIS_DATA_DIR or default Earth Engine credentials. Archived transfer evidence describes exact-grid Earth Engine consumer copies and does not establish present access. The established retrieval path is the shared producer transfer or authenticated downloads documented in `analysis/change/README.md`. Full environmental TIFFs are needed for index mask audits. Older and current producer seasons differ, and LST is daytime satellite surface temperature in °C. Pixel spacing does not imply independent thermal observations at 30 m.

## Audit leads checked against frozen outputs

- The 2020–2025 pairwise row of `results/change/phase2/final/v1/builtup_change.csv` has 1,202,704 common pixels and 740,460 versus 289,752 mapped built-up pixels. At 900 m² per pixel the arithmetic gives 666.414 and 260.7768 km², a mapped change of −405.6372 km². This is a reproduction from the published counts, pending independent classification evidence.
- The integrated report documents small or absent water test support, scale/permutation sensitivity and 46 boundary eligibility disagreements per year with Navya's old tables. Water omission and out-of-range indices need raw data and independently dated reference evidence.
- The annual summary lists 12,211 tested cells each year at B=999. The integrated report records B=4999 persistence of 102.6684 km² at 300 m and 64.9566 km² at 600 m. Retain these as distinct runs.

## Priority and dependency decisions

The audit supports retaining F01 first. Its reach and impact estimates remain unchanged; scientific confidence in conversion validation is lower until the source and reference sampling gaps are addressed. The remaining RICE figures are planning estimates. No new usage data support numerical rescoring. G00 precedes F01, then the highest feasible independent branch is F02 once the 2020 thermal and count inputs are usable. F03 requires independent transition validation. Proceed with F04 when dated facility data exist and F05 after F02 and suitability checks. F06 needs dated lake and green-space boundaries. F09 needs a frozen annual hotspot/thermal release and temporal protocol. F10 requires F01 per-period gates and F11 also requires out-of-sample model validation. F07 and F08 are deferred.

| Work | Existing implementation / outstanding input and owner |
|---|---|
| G00 | Reuse grid and validity helpers. Wide cell-year contract, projected in-AOI support and pixel-joint period store are pending. Dayal/Navya/Parth to supply or authorize manifest-bound TIFFs for the pilot. |
| F01 | Existing aggregate transition and upstream QA evidence. Needs rule-based cell flags, explicit period gates and independent class/transition audit. Parth and independent reviewers to agree pass criteria before final labels and collect dated references. |
| F02 | No existing population aggregation. Pulkit to acquire a documented 2020 count raster plus coverage metadata; Navya to sign off thermal support. |
| F03 | Existing thermal associations and transition tables do not implement matching. Parth and Navya to clear classification and same-pixel thermal support. |
| F04 / F05 / F06 | No integrated implementation found. Pulkit needs dated facilities and suitability assumptions; Navya needs dated independent water and vegetation boundaries. |
| F09 / F10 / F11 | No temporal predictive backtests or composition scenarios found. Existing RF/SVM/CART accuracy is contemporaneous classification. Pulkit/Parth/Navya to freeze evaluation and provenance before outcomes. |
| F07 / F08 | Deferred presentation and evidence assistant. |

The existing Node smoke test passed at M0. The default Python 3.14 lacked pytest; use an isolated GIS test environment for the full Python baseline.

The common-footprint rows in `class_area.csv` confirm that class 4 has 0 mapped pixels in 2015 and 2025. Counts for 2005, 2010 and 2020 are 13,712, 1,941 and 12,226 respectively. All nonempty reported legacy cell-mean NDVI/NDBI/NDWI values are within [-1,1] in the five `results/thermal/cell_stats_*.csv` tables. A cell mean can hide individual out-of-range pixels. Raw environmental rasters and corresponding reflectance are still required to verify the pixel-level concern and its cause.
