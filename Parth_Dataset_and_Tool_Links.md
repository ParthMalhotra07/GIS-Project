# Parth — sources and input files

Create labels/schema.md, labels/sites.csv and labels/review.csv. Assign one AOI sector per human reviewer. Give each site a stable point_id, spatial block and UTC/ISO image date; keep a year-specific row even for a repeat site. Visual inspection and confidence are human inputs. The agent can check duplicates, missing dates and class support. A blank template is a valid first PR.

- [Earth Engine classifier and validation examples](https://developers.google.com/earth-engine/guides/classification)
- [Google Earth Pro for dated historical imagery](https://www.google.com/earth/about/versions/)
- [Sentinel-2 harmonized surface reflectance](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S2_SR_HARMONIZED)
- [WorldCover 2020 reference map](https://developers.google.com/earth-engine/datasets/catalog/ESA_WorldCover_v100)
- [Landsat 5 bands, scale factors and QA](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LT05_C02_T1_L2)
- [Landsat 8 bands, scale factors and QA](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2)
- [Landsat 9 bands, scale factors and QA](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_L2)

## Internal handoff

Read config/classes.csv and Dayal’s stack_YYYY.tif. Work in gee/lulc/ and labels/. Before imagery is ready, create the label template and a QGIS/Google Earth reference guide. Start with 2020 and one example of each class.

Read the producer manifest for real input locations. Keep private project and asset identifiers in team configuration.
