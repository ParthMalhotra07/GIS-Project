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
cells; 399 cells have fewer than 100 eligible centres. The historical consumer
cell denominators match exactly. A polygon made from four projected corners
disagrees at 277 pixels; it is an approximation of curved geographic edges.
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

Source implementation and synthetic regression checks are being validated.
Real export, reopened verification and sensor sensitivity records will be
added here before branch delivery. Until those records exist, do not treat
the new source manifest as producer-ready.

Parth must consume the v2 contract, regenerate compatible classifications and
metadata, and rerun his QA. Navya must derive her next outputs from v2 sources,
retaining independent thermal gaps. Pulkit must rerun dependent matched-period
comparisons and thresholds after those compatible products exist. Existing
published analyses describe historical inputs; none are silently relabelled v2.
The frozen `gee/prep/legacy_grid_v1.json` preserves the historical Jan–Mar
pilot/final reproduction path while current `config/grid.json` governs v2.

Consumer access under teammates' accounts remains `not_evaluated`. Independent
dated reference validation remains `not_evaluated`; Landsat-derived development
labels are not independent truth. Producer source QA cannot establish independent
classification accuracy or downstream scientific conclusions.

No credentials or private rasters belong in Git. New private TIFFs go under
ignored `GIS_DATA_DIR/final/shared_contract_v2/`; evidence goes in this directory,
and a separate `manifests/dayal_shared_contract_v2.csv` records validated exports.
See `gee/prep/README.md` for Python API commands and the Windows environment.
