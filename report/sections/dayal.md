# Dayal — Phase 1 preprocessing

The configured study rectangle is 77.55–77.85 E, 12.65–12.95 N (WGS84).
Analysis uses an exact north-up EPSG:32643 30 m grid with a versioned integer
pilot window. Spatial details and review gaps are in docs/decisions/aoi.md.

The 2020 adapter selects Landsat 8 Collection 2 Tier 1 Level 2 L2SP scenes during
[2020-01-01,2020-04-01). Fill, clouds, cirrus, shadow, snow and saturation are
excluded before scaling. Six common-valid optical bands and independently valid
surface temperature are median-composited, preserving persistent thermal gaps.
QA counts jointly valid optical observations and valid thermal observations
separately. No interpolation, consumer indices or model training are performed.

Synthetic tests validate scaling, water retention, separate masks/counts and
raster/grid contracts. These are implementation evidence, not measurements of
2020 coverage. Real source scenes, coverage and representative samples remain
unavailable because the authenticated account cannot use the candidate EE
project. No real export, shared access or Parth alignment is claimed.

Current evidence: results/prep/access.json and results/prep/validation.md.
Ready pilot manifest rows will be published only after actual asset/TIFF
reopening, validation and access checks. Phase 1 is not yet complete.
