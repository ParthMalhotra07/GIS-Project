# F06 lake and vegetation surface-temperature profiles

The backend and adjusted comparison are fixture-tested on audited main `68c989accdcc0de7fe2db10d9cc478ba6ae59079`. A dated 2020 WorldCover source package is ready for review. The real F06 command wrote `missing_thermal_release`; there are no new Bengaluru temperature contrasts, cooling distances or effect estimates.

## Site-source evidence

The ESA WorldCover 2020 v100 tile N12E075 is a native 10 m nominal, geographic, Sentinel-derived classification. Download date and the annual observation window are recorded separately. The importer retained 4-connected class-10 polygons with at least one hectare of projected area, a representative point inside the study boundary and no contact with the padded native crop edge. It produced **1,518 tree-cover candidate outlines** from 32,163 class-10 components. It also imported **1,184 class-80 polygons intersecting the study area** solely as permanent-water exclusion masks. These are neither a parks inventory nor an inventory of independently confirmed lakes. Source and derived geometry checksums, original grid window and exactly dated attribution are recorded in the local source manifest. [ESA WorldCover data and attribution](https://esa-worldcover.org/en/data-access) · [ESA class legend](https://developers.google.com/earth-engine/datasets/catalog/ESA_WorldCover_v100)

A manual reopen of the original tile found all 161 pixels inside candidate `worldcover-2020-10-002717` to be valid class 10. Its projected area is 13,440.22 m². This checks the transformation of source labels into polygons. Local boundary accuracy and the annual footprint's correspondence to the thermal acquisition season still require review. A dated lake inventory or locally checked 2020 water outlines with distinct lake identities are required for the lake analysis. The JRC yearly product can support footprint review through 2021. It separates seasonal and permanent water and requires an authenticated export in the documented Earth Engine workflow. [JRC yearly history](https://developers.google.com/earth-engine/datasets/catalog/JRC_GSW1_4_YearlyHistory)

## Method and deliverables

Distances are projected metres from site boundaries. The primary scenario uses 0–300, 300–600, 600–900 and 900–1200 m, with a 1 ha minimum site and 80% minimum thermal coverage per band. The sensitivity scenario jointly widens the bands to 400 m, increases minimum site area to 2 ha and coverage to 90%. Thermal summaries are at the 300 m cell scale. Within overlapping geometry, each clipped cell claims its overlapping portion for the site with the nearest boundary to that cell's representative point, with site ID breaking ties. Areas outside the analytical footprint and inside any supplied site or mapped permanent-water mask are excluded. Overlaps are allocated once, then intersected with exterior bands. Site-band rows report clipped area and area assigned elsewhere separately. Whole-cell thermal coverage and temperature represent the intersecting portion. Subcell support and subcell gradients remain unresolved.

Each site compares eligible bands with its own outer band. Mean and weighted median temperature, valid area and contributing cell count trace each comparison. The profile plot shows the median of per-site contrasts by site type, and the map layer shows the actual assigned primary band footprints. The reference is unavailable if its thermal coverage fails. A thermal-only profile uses the reviewed LST data. Covariate summaries and adjusted comparisons require independent validation of the shared land-cover layer. Adjusted comparisons use cells with full thermal and land-cover coverage, take within-site differences against the outer band, and regress those differences on band intercepts and differences in vegetation and built-up fractions. The summary compares raw and adjusted contrasts on the same complete-cell support. Elevation remains unavailable. Intersecting site neighborhoods and sites in the same 3 km spatial block share a dependence group. The adjusted model needs at least five groups, and cluster bootstrap intervals are withheld when too many refits are singular. Small site counts are descriptive only. Observational comparisons can reflect terrain, urban form, shading and site selection, and support no precise cooling radius.

The outputs are `cooling_distance.csv`, `cooling_summary.json`, `cooling_bands.geojson`, `cooling_profiles.png` and a checksummed manifest. The thresholds are versioned initial choices pending scientific review. The feature supports 2020 initially. Cross-year causal or thermal transfer claims are outside this milestone.

## Reproduce

```sh
curl --fail --location --output /tmp/worldcover-2020-N12E075.tif \
  https://esa-worldcover.s3.eu-central-1.amazonaws.com/v100/2020/map/ESA_WorldCover_10m_2020_v100_N12E075_Map.tif

python -m analysis.upgrade.cooling_source \
  --source /tmp/worldcover-2020-N12E075.tif \
  --output GIS_DATA_DIR/upgrade/worldcover-2020-cooling --download-date 2026-11-28

python -m analysis.upgrade run-cooling \
  --release results/upgrade/upgrade-pilot-v1 \
  --site-manifest GIS_DATA_DIR/upgrade/worldcover-2020-cooling/site_manifest.json \
  --config config/upgrade_cooling.json --review /path/to/f06-review.json \
  --output results/upgrade/cooling-v1
```

Use the actual download date when repeating source acquisition. The local source package is in `GIS_DATA_DIR/upgrade/worldcover-2020-cooling/` and remains outside Git. A site manifest supplies source ID, version, observation year, fixture flag, attribution, license and SHA-256 of the relative GeoJSON path. Features carry `site_id`, `site_type`, `source_feature_id`, and `observation_year`, with optional `observation_date`. Types are `lake`, `vegetation` and `permanent_water_mask`. The real review uses the F02 thermal review fields and adds `site_manifest_sha256` and `site_evidence`. To use G00 cover fractions, it also needs `land_cover_validation_status` equal to `validated` and `land_cover_evidence`. Navya owns thermal and seasonal review. Dated lake identities and geospatial review of the tree candidates are pending.

## Verification

The known fixture's near band has 90 m² clipped area and 60 m² valid coverage. The latter splits equally between 20 °C and 28 °C, giving a 24 °C mean. Its outer band is 30 °C, so the contrast is −6 °C. A second fixture verifies nonduplicated overlap, masked water, and an absent outer reference. A grouped model fixture reproduces an adjusted −2 °C coefficient and withholds a fit when dependence reduces the data to one group. These temperatures are generated test values. The real CLI block is recorded in `/private/tmp/gis-f06-real-status/cooling_summary.json`.

The final full run passed 163 Python tests, including 5 F06 tests, and one JavaScript test file. There were no failures or skips. Python emitted 15 warnings from legacy projection and hotspot dependencies. The fixture CLI's exports are under `/private/tmp/gis-cooling-verified/test_cooling_cli_date_gate_and0/fixture-cooling/`. The next independent backend feature is F09 once the annual thermal and hotspot provenance is frozen.
