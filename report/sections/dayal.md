# Dayal — real Phase 1 pilot

The WGS84 AOI is 77.55–77.85 E, 12.65–12.95 N. An exact north-up EPSG:32643
30 m grid defines a 400×500 pilot window, offset column 300/row 100 from the
full grid. EE pilot affine is [30,0,785640,0,-30,1430340]. No teammate grid
approval or Parth alignment is inferred; see docs/decisions/aoi.md.

Six Landsat 8 Collection 2 Tier 1 Level 2 L2SP acquisitions cover
[2020-01-01,2020-04-01). Fill, dilated cloud, cirrus, cloud, shadow, snow and
saturation are excluded before scaling. Six jointly valid optical bands and
independently valid temperature are median-composited; separate QA counts
retain optical support during thermal gaps. No interpolation or consumer
indices/statistics were implemented.

The real v2 assets and matching GeoTIFFs were reopened and checked against
all affine coefficients, bounds, dimensions, bands, types, units, nodata and
masks. Every band has 200,000/200,000 valid pilot pixel centers, with 2–6
observations. No persistent thermal gaps occur in this selected pilot; gap
behavior is tested with clearly synthetic fixtures. Actual scene IDs, per-band
coverage, 21 matching EE/TIFF samples and hashes are under results/prep/.

Initial v1 exports completed but failed reopening: one extra west-edge column.
They are preserved as rejected. v2 uses a 1 m export-boundary inset preserving
every intended center; its exact required grid passed. Fractional EE mask weights
on 1,000 edge pixels are documented; binary mask>0 validity agrees with QA.

Producer delivery is real and validated. Navya's account/read confirmation is
pending, so manifest v2 status is consumer_access_pending, not ready. Owner-
reported sharing is not treated as observed consumer access. Parth's real TIFF
was inaccessible; his season differs (ending April 30 exclusive). Pulkit's cell
numbering and coverage denominator agreement remain unresolved. No teammate
acceptance, export compatibility or completed downstream access is invented.

## Phase 2 — matching 2015/2020 producer delivery

The existing 2020 v2 assets were reused and reopened; no 2020 export was rerun.
A matching real 2015 v2 pilot was exported from four Landsat 8 C2 T1 L2SP scenes
(January 13/29, February 14, March 18), with the unchanged AOI, grid, pilot window,
January 1–April 1 exclusive season and preprocessing rules. It was reopened with
matching GeoTIFFs and checked against all metadata and mask/count contracts.

Both years have 200,000 valid pilot pixels per band and 100% paired coverage.
The 2015 QA counts are 1–4, versus 2–6 in 2020; separate per-band coverage and
counts are retained. Temperature ranges are 296.6482–317.1563 K in 2015 and
296.9114–318.0758 K in 2020. Distributions and quality flags are recorded without
clipping QA-valid reflectance: 29 negative blue pixels and one SWIR2 value above
one in 2015, versus 44 negative blue pixels and no values above one in 2020.
Candidate lake/industrial/vegetation samples remain mixed pixels, not independent
ground truth; the 2015 lake median has a stronger vegetation/NIR response.

No Navya implementation was available. Dayal's small read-only consumer smoke
loaded all bands and checked NDVI and Celsius at candidate sites against TIFF
values for both years. Every run used Dayal's credentials, not Navya's; no
consumer access or acceptance is claimed. Producer-ready manifest status is now
tracked separately from consumer_access.json, as explicitly required by Phase 2.

Current Parth aligned_v2 assets were also reopened read-only. Their affine and
pilot window match, while full dimensions differ (1099×1119 versus 1100×1120).
Their season is not encoded; original code's Jan–April choice remains a temporal
provenance concern. Pulkit's cell-ID and denominator agreements remain open.
No full-study five-year exports, environmental raster production, change/hotspot
analysis, or Parth/Navya module changes were made. See results/prep/phase2/validation.md
and docs/phase2_handoff.md for reproducible inputs, evidence and limitations.
