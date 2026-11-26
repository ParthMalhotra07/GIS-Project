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
