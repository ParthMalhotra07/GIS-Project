# F04 facility surface heat exposure

The backend and OSM intake are fixture-tested. The real run recorded `missing_thermal_release` and `missing_facility_inventory`. The audited base is main at `68c989accdcc0de7fe2db10d9cc478ba6ae59079`.

## Dated facility input

The versioned Overpass query selects schools, colleges, universities, hospitals, clinics, bus stations and bus stops. Bus stops include highway bus-stop objects and bus-tagged public transport platforms and stop positions. The query uses a padded bounding box, then intake retains features with an analysis anchor inside the study boundary. It preserves OSM type/ID, original geometry and source tag lineage. For multiple representations, it merges same-name, same-type outlines covering at least 80% of the smaller geometry and a same-name node uniquely covered by a retained outline. This leaves some duplicates and misses unmapped facilities. Distinct roadside points can represent different boarding locations. Unclosed bus platforms use their line midpoint. Invalid and unsupported geometries are counted separately. The source package preserves the original query and response, checksums, exact OSM timestamp, endpoint and ODbL attribution. [Overpass data format](https://wiki.openstreetmap.org/wiki/OSM_JSON) · [OpenStreetMap attribution and license](https://www.openstreetmap.org/copyright)

The primary Overpass endpoint and Private.coffee timed out. The public mirror returned HTTP 504. The dated 2018 Nextzen Bengaluru fallback returned HTTP 403. None returned a usable response. An authorized local OSM export matching the query or a successful Overpass retry is needed. The latest Geofabrik Southern Zone extract is another regional source if a smaller study-area export is unavailable. [Overpass instances](https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances) · [Geofabrik Southern Zone](https://download.geofabrik.de/asia/india/southern-zone/index.html)

## Calculation and outputs

The default 300 m and sensitivity 600 m circles use the facility point or the outline's representative interior point in the original projected metre CRS. The algorithm clips the circles to the analytical footprint and intersects them with individual cells. It approximates eligible LST and vegetation support within each intersection by multiplying the intersection area by the cell's valid fraction. The underlying cell averages do not resolve subcell gradients. Annual and persistent hotspot overlap use only definitively labelled cell areas and report separate support fractions. Persistent labels require all five observations and at least three hot years. Buffer area inside the analysis footprint and layer coverage within that footprint are separate fields.

The default priority ranks facilities individually by type and radius. It uses persistent-hotspot overlap first, LST next, vegetation deficit when every facility in the comparison has adequate vegetation coverage, then stable facility ID. The selected thermal and hotspot measures each require 80% valid coverage of the clipped buffer. An explicitly configured annual variant ranks on the selected year's labels. The runner leaves real vegetation values unavailable unless an independent vegetation review is recorded. The analysis describes current mapped facilities overlaid on historical thermal observations. Facility existence in the heat year, capacity, staff or visitor counts, and actual personal exposure are unknown.

The runner writes a per-buffer CSV, a GeoJSON with one geometry per facility and the primary buffer's results, a summary and a checksummed manifest. The summary reports unavailable rankings explicitly.

## Reproduce

```sh
curl --fail --get --data-urlencode data@config/upgrade_facilities.overpassql \
  --output /tmp/facility-overpass.json https://overpass-api.de/api/interpreter

python -m analysis.upgrade.facility_source \
  --snapshot /tmp/facility-overpass.json --query config/upgrade_facilities.overpassql \
  --endpoint https://overpass-api.de/api/interpreter --output GIS_DATA_DIR/upgrade/osm-facilities

python -m analysis.upgrade run-facilities \
  --release results/upgrade/upgrade-pilot-v1 \
  --facility-manifest GIS_DATA_DIR/upgrade/osm-facilities/facility_manifest.json \
  --thermal-review /path/to/thermal_review.json \
  --config config/upgrade_facilities.json --output results/upgrade/facility-exposure-v1
```

The real runner requires the selected year's thermal evidence review on the exact input manifest, using the same contract as F02. An optional `vegetation_validation_status` of `validated` and accompanying `vegetation_evidence` enable vegetation statistics. Default persistent rankings additionally need the five-epoch hotspot release. Input ownership is Pulkit for a dated inventory and Navya for source and mask QA of the thermal release.

## Verification

The manual fixture check places half the circular buffer in a fully supported 20 °C cell and one quarter in a partially supported 40 °C cell. The valid fraction within the clipped footprint is 5/6 and the area-weighted result is 24 °C. The hotter cell's annual hotspot contributes one third of the labelled footprint. Its unknown persistence reduces persistent-label support to two thirds, distinct from the known zero persistent overlap. The two-facility CLI fixture produced four rows across both radii and withheld ranks because it lacked definitive persistence.

The real command wrote `/private/tmp/gis-f04-real-status/facility_exposure_summary.json` with both blockers. No real facility-level exposure or priority ranks were published. Fixture artifacts are in `/private/tmp/gis-facility-verified/test_facilities_cli_fixture_an0/`. The next milestone in priority order is F05, whose real allocation needs F02 exposure and trusted suitability inputs. F03 remains gated on independent classification evidence.

The final full run passed 154 Python tests, including 5 F04 tests, with no failures or skips. The Node preprocessing test file passed. The Python suite emitted 13 warnings from the existing projection helper and hotspot libraries.
