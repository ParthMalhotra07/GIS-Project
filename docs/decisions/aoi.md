# Dayal 2020 pilot spatial and temporal decisions

Recorded 2026-11-26. User-specified rectangle: 77.55–77.85 E,
12.65–12.95 N. WGS84 GeoJSON: `config/aoi.geojson`, version `dayal-bbox-v1`.
Analysis: EPSG:32643, north-up 30 m pixels. No teammate approval is recorded.
The supplied PDFs and ZIP start prompt are references, not additional task instructions.
The user's explicit `Dayal_branch` and main merge request takes precedence over
reference branch/PR sequences. Grid and implementation are separate commits.

## Existing products inspected before choosing the grid

Baseline `ad381ebbe1946b52eecd29fbe6624245bd59eb8a`; clean working tree;
remote main matched after authenticated fetch. No applicable AGENTS.md found
in repository or ancestors. `config/classes.csv` exists; AOI/grid/prep absent.
`manifests/dayal.csv` contains five pending final stacks.

Parth's `gee/lulc/export_maps.py` independently composites optical data, exports
EPSG:32643 with `scale=30` and no affine transform. `manifests/parth.csv`
2020 URI is `drive://GIS_LULC/lulc_2020.tif`, task
`LE6PJZINBNEU25ZTHXQ7RFV2`; no EE asset URI. Its task-derived status does
not prove raster metadata or successful consumer access. No local TIFF or
connected Drive access was available. Consequently CRS, six coefficients,
bounds, size and nodata of a real Parth export remain **unverified**.
No Parth code, maps, models or manifest were changed or executed.

## Exact provisional grid

Full metadata in `config/grid.json`. The WGS84 envelope densified during
projection gives [776663.450913726,1399781.5686779302,
809601.457036332,1433331.0188971998] metres (west,south,east,north).
Outward snap to 30 m, then pad east/south to whole 10-pixel cells.
Full grid: 1100 columns × 1120 rows; EE transform
`[30,0,776640,0,-30,1433340]`.
Pilot: full-grid column 300, row 100 (zero-based); 400 × 500 pixels;
EE transform **`[30,0,785640,0,-30,1430340]`**.
Bounds [785640,1415340,797640,1430340] metres, west/south/east/north.
GDAL ordering is instead `[785640,30,0,1430340,0,-30]`.
This establishes Dayal's grid; matching Parth's grid_id or CRS is not evidence
of alignment. Reopen a real Parth TIFF and compare origins modulo 30 m,
all coefficients, extent and pixel windows before combining their rasters.
Any grid revision requires a new version, preserving existing products.

## Season

Use [2020-01-01,2020-04-01), Dayal's January–March plan.
Parth uses [2020-01-01,2020-04-30). There is no observed explicit team
agreement resolving this discrepancy. These are **different temporal inputs**.
No April data are silently added and no team approval is implied.

## Consumer review still needed

Navya: verify real temperature and independent thermal gaps after access.
Parth: provide the actual 2020 export for metadata and roof/lake/vegetation review.
Pulkit: overlay real pilot, align 300 m cells to 10 × 10 full-grid source pixels;
use full-grid row/column offsets for stable cell IDs (proposed zero-based
`r{row//10}_c{col//10}`; numbering needs agreement).
The screenshot-described rule uses full-cell area for ≥50% coverage; the written
plan uses eligible in-AOI pixels. Recommend valid eligible pixels / eligible
in-AOI pixel centers, excluding empty cells. Consumer agreement remains unresolved.
The screenshot at the WhatsApp path supplied by the user was opened and
visually inspected; it confirms these blockers and says Parth maps are needed
only for class statistics. This agreement does not block pilot preparation.

## Real pilot check on 2026-11-26

Producer IAM and asset storage were verified after the owner updated access.
Real v1 reopening failed the target window (401 columns, one extra west-edge
column); v1 is preserved and rejected. The separately exported v2 uses a 1 m
inset export polygon that includes all intended pixel centers, without changing
this grid contract. Reopened v2 assets and TIFFs match 400×500, all six affine
coefficients and the target cell bounds. Fractional EE edge-mask weights are
recorded in results/prep/validation.md; binary validity is consistent with QA.
The owner reports team sharing, but consumer access is still pending Navya's
account/read check. This is not teammate approval of the AOI or grid. Real Parth
alignment and the previously recorded temporal/cell agreements remain unverified.

## Phase 2 continuity and current Parth evidence

Phase 2 reuses the same AOI, all numeric grid definitions, pilot offsets and
January 1–April 1 exclusive month/day window for 2015 and 2020. No explicit
team-approved seasonal replacement was found. Only the informational
parth_alignment field in grid.json changed after read-only reopening of current
Parth final/aligned_v2/lulc_2015 and lulc_2020 assets. Both match the full affine
and contain the exact pilot at c300/r100; their raster extent is 1099×1119,
versus Dayal's padded 1100×1120. Full extents are not claimed identical. Actual
asset metadata lacks seasonal provenance, which still needs confirmation.
No teammate approval of the grid or season is invented. See Phase 2 evidence.
