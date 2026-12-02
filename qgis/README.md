# QGIS workflow — heat-risk decision support

Everything here builds on `qgis/heatrisk.gpkg`. That file is generated, not committed:

```bash
python -m heatrisk.build                         # writes qgis/heatrisk.gpkg (+ results/heatrisk/v1, web/data)
python3 qgis/build_project.py                    # writes qgis/heatrisk.qgz (needs PyQGIS ≥ 3.28)
```

You can also run `build_project.py` from QGIS itself: open **Plugins → Python Console →
Show Editor**, open the file, then press **Run**. Afterwards, open `qgis/heatrisk.qgz`.

Tested headless with QGIS 3.34.4 (Prizren). The script builds the project and the
print layout, and the layout exports to PNG.

## What the project contains

| Group | Layers |
|---|---|
| Context | Lakes ≥ 2 ha (OSM), Namma Metro stations (OSM), 800 m Yellow Line straight-line buffers and walking catchments, schools / health / bus stops (OSM) |
| Analysis | Greening priority (top 200), emerging 2025 hotspots, persistent hotspots, Δ relative LST 2015→2025 |
| Relative LST by year | 2005, 2010, 2015, 2020, 2025 (cell minus corridor median, °C) |
| Heat by year (animate) | `cells_by_year`, with start and end dates set for the Temporal Controller |
| Layout | **Heat-risk A3**: map, legend of visible layers only, scale bar, sources |

## Step-by-step tasks (each one gives a figure for the report)

1. **Animation 2005 → 2025.**
   - Turn on *Heat by year (animate…)*.
   - Open **View → Panels → Temporal Controller** and choose *Animated temporal navigation*.
   - Set the step to 5 years and press ▶.
   - To save the frames, use the 🎬 *Export animation* button, then join them into a GIF or MP4.
2. **Walking catchments.**
   - Turn on **Yellow Line 800 m walking catchments** and compare with the straight-line
     buffers. You can also open `web/data/walking_catchments.geojson` directly in QGIS.
   - Inspect `needs_entrance_review` on BTM Layout. The polygons reflect Valhalla's
     pedestrian network from mapped station points. The matched temperature analysis uses the buffers.
   - Refresh the public routing snapshot with `python -m heatrisk.walking`, then rebuild the GeoPackage.
3. **Reproduce the Gi\* hotspots in QGIS.**
   - Install the *Hotspot Analysis* plugin.
   - Run it on `cells` with field `lst_c_2025`, *Queen contiguity*, and 999 permutations.
   - The committed result (`hot_2025`) uses the same statistic with a Benjamini–Hochberg
     correction, so expect slightly fewer cells in our layer.
4. **Historical lakes.**
   - Use **Raster → Georeferencer** to georeference a Survey of India toposheet (1:50 000,
     find the sheet covering 12.65–12.95° N, 77.55–77.85° E on the SOI index) to EPSG:32643, with at least 6 GCPs at
     road junctions and a thin-plate spline.
   - Digitise the old lake outlines and compare them with the `lakes` layer. Lost or
     shrunken lakes go in the report.
5. **3D view.**
   - Install *Qgis2threejs*.
   - Set the DEM to *flat*. On `cells`, use *Polygon → Extruded* with height =
     `max(0, "rel_lst_2025") * 60` and colour from the layer style.
   - When `data/heatrisk/context_per_cell.csv` exists (see below), use
     `"bldg_height_m_2023" * 10` as the height instead, to show buildings against heat.
   - Export as a web page or a PNG.
6. **Print the map.**
   - Open **Project → Layouts → Heat-risk A3**, switch layer visibility as needed, and
     choose **Export as PDF**.
7. **Quick web map (optional).**
   - *qgis2web* can export the project as a Leaflet page.
   - The full interactive dashboard is in `web/` (see `web/README.md`).

## Population and building height

The heat-risk build detects the [prepared native GHS-POP crop](../docs/upgrade/population_exposure.md)
or accepts its manifest via `--population-manifest`. It adds estimated 2020 residents to the
`cells` layer and uses those estimates as the exposure term in the greening score.
`python -m heatrisk.building_source` refreshes the 2016 and 2023 Open Buildings height
and presence inputs from Google's public rasters. Run `python -m heatrisk.build` to update the
GeoPackage and `results/heatrisk/v1/vertical.json`.

## Data and licences

- Landsat Collection 2 Level 2 (USGS), through the thermal v2 release.
- OpenStreetMap © OpenStreetMap contributors, ODbL 1.0. Fetched on 2026-12-01 through
  Overpass. OSM coverage is uneven, so facility counts are lower bounds.
- GHS-POP R2023A (EC JRC) and Open Buildings 2.5D Temporal (Google), if exported.
