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

## Phase 3 full-study Landsat composites

The final v1 release uses the WGS84 `dayal-bbox-v1` study boundary and the
padded 1,100 × 1,120 EPSG:32643 common grid at 30 m. Pixel centers inside the
boundary define the 1,202,707 eligible observations per raster. The same
January 1 inclusive to April 1 exclusive window applies to all five years.
USGS Landsat Collection 2 Tier 1 Level-2 L2SP sources contribute eight Landsat 5
scenes in 2005, seven Landsat 5 scenes in 2010, four Landsat 8 scenes in 2015,
six Landsat 8 scenes in 2020 and eighteen scenes in 2025 from Landsat 8 and 9
(nine each).

The preprocessing adapter maps the sensor-specific reflectance and temperature
bands to a common schema, screens fill and adverse QA before scale and offset,
and calculates valid seasonal medians. All reflectance bands use joint optical
validity, and temperature uses its own validity and QA count. Coverage is
measured against in-AOI pixel centers. The QA mask distinguishes outside-AOI
pixels from in-AOI zeros. The full pixel arrays remain available through
versioned Earth Engine assets and matching GeoTIFFs. See the Phase 3 validation
record and manifest for provenance and observed distributions.

The five Parth aligned_v4 Earth Engine maps match the full affine and extent.
These products and Navya's existing thermal rasters have their own provenance.
Navya's source settings include April and use only Landsat 9 for 2025. This
difference remains relevant when comparing existing results with the Phase 3
release. Cross-sensor differences in reflectance response, sampling and scene
quality remain in the composites. Final consumer reads are pending.

Joint optical and thermal coverage were computed separately. Both groups had
1,202,669 valid centers in 2005, 1,202,673 in 2010, 1,202,704 in 2015, 1,202,707
in 2020 and 1,202,699 in 2025. Observation counts differed between groups in
2015, 2020 and 2025. The retained optical tails include a few Landsat 5 SWIR1
values above one and OLI-era negative reflectance values. The source probes
and distributions in the validation record identify these limitations.

## Phase 4 audit and reproducibility

The study AOI is the WGS84 rectangle 77.55–77.85°E and 12.65–12.95°N.
Its projected boundary was densified, snapped outward to a 30 m UTM zone
43N lattice and padded to multiples of ten pixels for 300 m cells.
Coverage uses projected pixel centers inside the original boundary.
The optical and thermal scales are DN × 0.0000275 − 0.2 and
DN × 0.00341802 + 149 K. Landsat 5 uses QA_PIXEL fill, dilated cloud, cloud,
shadow and snow bits. Landsat 8 and 9 additionally use the cirrus bit.
QA_RADSAT must be zero. Water is retained when valid. All medians use
only valid observations, with independent optical and thermal masks.

All ten final v1 assets and TIFFs passed a manifest-driven audit in both
formats. Independent coverage matched the published counts. No thermal-only
composite gaps occurred with optical support in the five delivered medians.
No-observation pixels remain distinct from areas outside the AOI. Sensor
response, scene selection and the flagged reflectance tails limit direct
interpretation of inter-year histogram differences.

The 2020 pilot was recomputed in a fresh Python environment and a detached
checkout at `cbaad0a96c7f292eb4c444095b3d9a48851d5159`. The six original
L2SP acquisitions matched, and the new audit stack and QA matched the
baseline values, binary masks and coverage after export and reopening.
Teammate access and review remain pending. See the
[Phase 4 validation record](../../results/prep/phase4/validation.md).

Source documentation includes the Earth Engine catalogs for
[Landsat 5](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LT05_C02_T1_L2),
[Landsat 8](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2),
and [Landsat 9](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_L2),
plus the [USGS quality assessment band definitions](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands).
