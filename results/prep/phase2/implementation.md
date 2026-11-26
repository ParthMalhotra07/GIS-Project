# Phase 2 implementation contract

Started 2026-11-26 from clean main c192b14; working branch Dayal_branch per
explicit user request. No applicable AGENTS.md found in repo/ancestors.
Shared guide and Dayal plan were reread as references; their embedded start
prompts were not executed. Grid/AOI files are preserved unchanged.

Phase 1 accepted producer inputs: 2020 pilot v2, producing commit 87c1101.
The rejected 2020 v1 products remain untouched. Current actual task/output
inventory is in initial_inventory.json. No Dayal 2015 tasks/assets were present.
No Navya module is present under gee/thermal in this checkout. Her access and
acceptance remain unconfirmed; no account request is repeated.

Both authorized years use Landsat 8 C2 T1 L2SP, January 1 inclusive to April 1
exclusive. That is the existing recorded fallback to Dayal's plan; no documented
team agreement to extend through April was found. Parth's original Jan–April
season remains a separate compatibility concern. No single-year widening.

The common runner now parameterizes only 2015/2020 year-dependent dates, IDs,
filenames and evidence directories. The AOI, full/pilot grids, masks, scales,
compositing, units, nodata and 1 m export-edge inset are unchanged. No 2020
replacement or full-study/five-year export is authorized or implemented here.

Separate evidence directories: results/prep/phase2/2015 and /2020. Existing
Phase 1 files stay as historical evidence. Root scene/coverage/sample tables will
retain previous records and add explicit year/scope/version/commit context.

Per Phase 2's explicit readiness contract, status=ready means producer-side
reopening and validation passed. Consumer access and acceptance are tracked
separately in year-specific consumer_access.json and smoke records. No ready
status claims Navya has used her account. This supersedes the Phase 1 convention
that combined validated output readiness with pending consumer access.

The read-only phase2 smoke command tests tiny NDVI and kelvin-to-Celsius
calculations against three real candidate sites, without exporting environmental
rasters or modifying Navya's module. Direct arithmetic retains QA-valid negative
reflectance; normalizedDifference would mask negative input bands. Zero
reflectance sum is masked; thermal and optical validity remain separate.

Official references checked:
- https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2
- https://developers.google.com/earth-engine/apidocs/ee-image-normalizeddifference

Existing focused tests were reused. New tests cover only year selection/season
invariance, unsupported-year rejection, 2015 filename/grid validation, smoke
negative-input/thermal-gap behavior and lossless evidence-table upserts.

Current Parth aligned_v2 assets were found via actual completed task destination
URIs and reopened. They share the exact full-grid affine, with a 1099×1119
coverage extent rather than Dayal padded 1100×1120. Pilot c300/r100 400×500
fits within both. This verifies lattice/pilot-window compatibility, not identical
full extents or temporal inputs. Asset metadata has no season properties. Only
the informational parth_alignment field in grid.json was updated; all grid/AOI
geometry and seasonal values remain unchanged.
