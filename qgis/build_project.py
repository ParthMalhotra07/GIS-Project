"""Build the heat-risk QGIS project from qgis/heatrisk.gpkg.

Run inside QGIS (Plugins > Python Console > Show Editor > open this file > Run), or headless:
    qgis_process run native:... is not needed; use:  python3 qgis/build_project.py  (with PyQGIS on PYTHONPATH)

Creates qgis/heatrisk.qgz with:
  * "Relative LST <year>" graduated layers (one per year, 2005–2025)
  * "Heat by year (animate…)" — layer cells_by_year (one polygon per cell-year), wired to the
    Temporal Controller for a 2005→2025 animation
  * Gi* hotspot persistence, emerging 2025 hotspots, greening priority (top 200), ΔLST 2015→2025
  * Yellow Line stations, 800 m catchments, OSM facilities, lakes
  * A print layout "Heat-risk A3" with map, legend, scale bar and title
Generate qgis/heatrisk.gpkg first with:  python -m heatrisk.build
"""
from __future__ import annotations

import os
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsDateTimeRange,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsMarkerSymbol,
    QgsPrintLayout,
    QgsProject,
    QgsRendererCategory,
    QgsRendererRange,
    QgsStyle,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsVectorLayerTemporalProperties,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QTime

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path(os.getcwd()) / "qgis"
GPKG = HERE / "heatrisk.gpkg"
OUT = HERE / "heatrisk.qgz"
YEARS = (2005, 2010, 2015, 2020, 2025)


def layer(name: str, title: str) -> QgsVectorLayer:
    lyr = QgsVectorLayer(f"{GPKG}|layername={name}", title, "ogr")
    if not lyr.isValid():
        raise RuntimeError(f"cannot open {name} in {GPKG}; run `python -m heatrisk.build` first")
    return lyr


def graduated(lyr: QgsVectorLayer, field: str, breaks: list[float], ramp: str, invert=False) -> None:
    colors = QgsStyle.defaultStyle().colorRamp(ramp)
    if invert:
        colors.invert()
    ranges = []
    for k in range(len(breaks) - 1):
        sym = QgsFillSymbol.createSimple({"outline_style": "no"})
        sym.setColor(colors.color(k / max(len(breaks) - 2, 1)))
        lo, hi = breaks[k], breaks[k + 1]
        ranges.append(QgsRendererRange(lo, hi, sym, f"{lo:g} – {hi:g}"))
    lyr.setRenderer(QgsGraduatedSymbolRenderer(field, ranges))


def flag(lyr: QgsVectorLayer, field: str, color: str, label: str) -> None:
    on = QgsFillSymbol.createSimple({"color": color, "outline_color": "#222222", "outline_width": "0.1"})
    off = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_style": "no"})
    lyr.setRenderer(QgsCategorizedSymbolRenderer(field, [QgsRendererCategory(1, on, label),
                                                         QgsRendererCategory(0, off, "other")]))


REL_BREAKS = [-12, -4, -2, -1, 0, 1, 2, 4, 12]


def animated_heat() -> QgsVectorLayer:
    """cells_by_year has one feature per cell-year with start/end dates for the Temporal Controller."""
    lyr = layer("cells_by_year", "Heat by year (animate with Temporal Controller)")
    graduated(lyr, "rel_lst", REL_BREAKS, "RdYlBu", invert=True)
    tp = lyr.temporalProperties()
    tp.setIsActive(True)
    tp.setMode(QgsVectorLayerTemporalProperties.ModeFeatureDateTimeStartAndEndFromFields)
    tp.setStartField("start")
    tp.setEndField("end")
    return lyr


def add_layout(project: QgsProject, extent_layer: QgsVectorLayer) -> None:
    lm = project.layoutManager()
    old = lm.layoutByName("Heat-risk A3")
    if old:
        lm.removeLayout(old)
    lay = QgsPrintLayout(project)
    lay.initializeDefaults()
    lay.setName("Heat-risk A3")
    page = lay.pageCollection().page(0)
    page.setPageSize("A3", page.Landscape)
    m = QgsLayoutItemMap(lay)
    m.attemptMove(QgsLayoutPoint(10, 25, QgsUnitTypes.LayoutMillimeters))
    m.attemptResize(QgsLayoutSize(300, 260, QgsUnitTypes.LayoutMillimeters))
    m.setExtent(extent_layer.extent())
    lay.addLayoutItem(m)
    title = QgsLayoutItemLabel(lay)
    title.setText("Electronic City–Anekal corridor: dry-season heat risk (Landsat Jan–Apr, 300 m cells)")
    f = title.textFormat()
    f.setSize(20)
    title.setTextFormat(f)
    title.attemptMove(QgsLayoutPoint(10, 8, QgsUnitTypes.LayoutMillimeters))
    title.attemptResize(QgsLayoutSize(400, 14, QgsUnitTypes.LayoutMillimeters))
    lay.addLayoutItem(title)
    leg = QgsLayoutItemLegend(lay)
    leg.setTitle("Legend")
    leg.setLinkedMap(m)
    leg.setAutoUpdateModel(False)
    visible = {lyr.id() for lyr in project.layerTreeRoot().checkedLayers()}
    lroot = leg.model().rootGroup()
    for node in list(lroot.findLayers()):
        if node.layerId() not in visible:
            node.parent().removeChildNode(node)
    for grp in list(lroot.children()):
        if hasattr(grp, "findLayers") and not grp.findLayers() and grp.nodeType() == 0:
            lroot.removeChildNode(grp)
    leg.attemptMove(QgsLayoutPoint(318, 25, QgsUnitTypes.LayoutMillimeters))
    lay.addLayoutItem(leg)
    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box")
    sb.setLinkedMap(m)
    sb.applyDefaultSize()
    sb.attemptMove(QgsLayoutPoint(12, 275, QgsUnitTypes.LayoutMillimeters))
    lay.addLayoutItem(sb)
    note = QgsLayoutItemLabel(lay)
    note.setText("Relative LST = cell minus corridor median for that year. Data: Landsat C2 L2 (USGS), "
                 "OpenStreetMap contributors (ODbL). Hotspots: Gi*, 999 permutations, BH q<0.05.")
    note.attemptMove(QgsLayoutPoint(318, 262, QgsUnitTypes.LayoutMillimeters))
    note.attemptResize(QgsLayoutSize(95, 30, QgsUnitTypes.LayoutMillimeters))
    lay.addLayoutItem(note)
    lm.addLayout(lay)


def build() -> Path:
    project = QgsProject.instance()
    project.clear()
    project.setCrs(layer("cells", "tmp").crs())
    root = project.layerTreeRoot()
    ctx = root.addGroup("Context")
    for name, title, style in (("lakes", "Lakes (OSM)", {"color": "#4a90d9", "outline_style": "no"}),):
        lyr = layer(name, title)
        lyr.setRenderer(lyr.renderer().clone())
        lyr.renderer().setSymbol(QgsFillSymbol.createSimple(style))
        project.addMapLayer(lyr, False)
        ctx.addLayer(lyr)
    st = layer("metro_stations", "Metro stations")
    st.renderer().setSymbol(QgsMarkerSymbol.createSimple({"name": "circle", "color": "#f5c400", "size": "3",
                                                           "outline_color": "#000000"}))
    catch = layer("station_catchments_800m", "Yellow Line 800 m straight-line buffers")
    catch.renderer().setSymbol(QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#c79a00",
                                                           "outline_width": "0.5"}))
    fac = layer("facilities", "Schools, health, bus stops (OSM)")
    cats = [QgsRendererCategory(g, QgsMarkerSymbol.createSimple({"name": shp, "color": col, "size": "1.6"}), g)
            for g, shp, col in (("school", "triangle", "#6a3d9a"), ("health", "cross_fill", "#e31a1c"),
                                ("bus_stop", "square", "#33a02c"))]
    fac.setRenderer(QgsCategorizedSymbolRenderer("group", cats))
    for lyr in (st, catch, fac):
        project.addMapLayer(lyr, False)
        ctx.addLayer(lyr)
    walking = QgsVectorLayer(f"{GPKG}|layername=station_walk_800m", "Yellow Line 800 m walking catchments", "ogr")
    if walking.isValid():
        walking.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"color": "0,0,0,0", "outline_color": "#2b9a7c", "outline_width": "0.6"}))
        project.addMapLayer(walking, False)
        ctx.addLayer(walking)

    an = root.addGroup("Analysis")
    specs = [
        ("priority_rank", "Greening priority (top 200)", None),
        ("emerging_2025", "Emerging hotspots 2025", None),
        ("persistent", "Persistent hotspots (≥3 of 5 years)", None),
        ("rel_lst_change_2015_2025", "ΔRelative LST 2015→2025 (°C)", [-6, -2, -1, -0.5, 0.5, 1, 2, 6]),
    ]
    for field, title, breaks in specs:
        lyr = layer("cells", title)
        if field == "priority_rank":
            lyr.setSubsetString('"priority_rank" BETWEEN 1 AND 200')
            graduated(lyr, field, [1, 25, 50, 100, 200], "Greens", invert=True)
        elif field in ("persistent", "emerging_2025"):
            flag(lyr, field, "#b2182b" if field == "persistent" else "#ef8a62", title)
        else:
            graduated(lyr, field, breaks, "RdBu", invert=True)
        lyr.setOpacity(0.85)
        project.addMapLayer(lyr, False)
        an.addLayer(lyr)
        an.findLayer(lyr.id()).setItemVisibilityChecked(field == "persistent")

    yr = root.addGroup("Relative LST by year")
    cells = layer("cells", "cells")
    for y in YEARS:
        lyr = layer("cells", f"Relative LST {y} (°C)")
        graduated(lyr, f"rel_lst_{y}", REL_BREAKS, "RdYlBu", invert=True)
        project.addMapLayer(lyr, False)
        yr.addLayer(lyr)
        yr.findLayer(lyr.id()).setItemVisibilityChecked(y == 2025)
    anim = animated_heat()
    project.addMapLayer(anim, False)
    root.addLayer(anim)
    root.findLayer(anim.id()).setItemVisibilityChecked(False)
    tc = project.timeSettings()
    tc.setTemporalRange(QgsDateTimeRange(QDateTime(QDate(2005, 1, 1), QTime(0, 0)),
                                         QDateTime(QDate(2030, 1, 1), QTime(0, 0))))
    add_layout(project, cells)
    project.setTitle("GIS Project – heat-risk decision support")
    project.write(str(OUT))
    return OUT


if __name__ in ("__main__", "__console__"):
    standalone = QgsApplication.instance() is None
    if standalone:
        app = QgsApplication([], False)
        app.initQgis()
    print("wrote", build())
    if standalone:
        app.exitQgis()
