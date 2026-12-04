#!/usr/bin/env python3
"""Run every heat-risk analysis and write results, the QGIS GeoPackage and dashboard data.

    python -m heatrisk.build                       # full run (999 Gi* permutations, ~5 min)
    python -m heatrisk.build --permutations 99     # quick run (fewer hotspots pass BH)

Outputs
  results/heatrisk/v1/   cells_heatrisk.csv, summary.json, metro.json, cooling.json,
                         exposure.json, vertical.json, priority_budget.csv
  qgis/heatrisk.gpkg     layers cells, cells_by_year (for animation), metro_stations, station_catchments_800m,
                         facilities, lakes (EPSG:32643)
  web/data/              cells.geojson, stations.geojson, lakes.geojson, summary.json (EPSG:4326)
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import YEARS, cooling, exposure, hotspots, metro, priority, vertical
from .data import CELLS_GPKG, ROOT, THERMAL, load_cells, load_thermal, release_meta
from .metrics import relative

DATA = ROOT / "data/heatrisk"
OUT = ROOT / "results/heatrisk/v1"
GPKG = ROOT / "qgis/heatrisk.gpkg"
WEB = ROOT / "web/data"
POPULATION_MANIFEST = ROOT / "GIS_DATA_DIR/upgrade/ghsl-2020-r2023a/population_manifest.json"


def _r(v, n=3):
    return None if v is None or not np.isfinite(v) else round(float(v), n)


def cell_table(cells, rel, hs, pr, fac, a, pop, ctx) -> list[dict]:
    rows = []
    for i, cid in enumerate(cells.cell_id):
        r = {"cell_id": cid, "row": int(cells.row[i]), "col": int(cells.col[i]),
             "area_km2": _r(cells.area_km2[i], 4)}
        for y in YEARS:
            r[f"lst_c_{y}"] = _r(rel[f"lst_c_{y}"][i], 2)
            r[f"rel_lst_{y}"] = _r(rel[f"rel_lst_{y}"][i], 2)
            r[f"ndvi_{y}"] = _r(rel[f"ndvi_{y}"][i])
            r[f"ndbi_{y}"] = _r(rel[f"ndbi_{y}"][i])
            r[f"ndwi_{y}"] = _r(rel[f"ndwi_{y}"][i])
            r[f"gi_z_{y}"] = _r(hs["annual"][y]["z"][i], 2)
            r[f"hot_{y}"] = int(hs["annual"][y]["hot"][i])
        r["hot_years"] = int(hs["hot_years"][i])
        r["persistent"] = int(hs["persistent"][i])
        r["emerging_2025"] = int(hs["emerging"][i])
        r["rel_lst_change_2015_2025"] = _r(rel["rel_lst_2025"][i] - rel["rel_lst_2015"][i], 2)
        for g, v in fac.items():
            r[f"n_{g}"] = int(v[i])
        r["population_2020"] = _r(pop[i], 1) if pop is not None else None
        r["dist_yellow_m"] = round(a["dist_yellow_m"][i])
        r["nearest_yellow"] = str(a["nearest_yellow"][i])
        r["metro_treated"] = int(a["treated"][i])
        r["metro_control_pool"] = int(a["control"][i])
        r["priority_score"] = _r(pr["score"][i])
        r["priority_rank"] = int(pr["rank"][i])
        r["indicative_cooling_c"] = _r(pr["indicative_cooling_c"][i], 2)
        r["ndvi_gain_needed"] = _r(pr["ndvi_gain"][i])
        if ctx is not None:
            for k in ("bldg_presence_2023", "bldg_height_m_2023"):
                if k in ctx:
                    r[k] = _r(ctx[k][i])
        rows.append(r)
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def jdump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)) + "\n",
                    encoding="utf-8")


def write_spatial(rows, stations, lake_path: Path, fac_path: Path) -> None:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import Point

    g = gpd.read_file(CELLS_GPKG)[["cell_id", "geometry"]].merge(pd.DataFrame(rows), on="cell_id")
    st = gpd.GeoDataFrame(pd.DataFrame([{k: v for k, v in s.items() if k not in ("x", "y", "lines")} for s in stations]),
                          geometry=[Point(s["x"], s["y"]) for s in stations], crs=32643)
    catch = st[st.line.str.contains("yellow")].copy()
    catch["geometry"] = catch.buffer(metro.TREAT_M)
    fac = pd.read_csv(fac_path)
    fac = gpd.GeoDataFrame(fac, geometry=gpd.points_from_xy(fac.lon, fac.lat), crs=4326).to_crs(32643)
    lakes = gpd.read_file(lake_path).to_crs(32643)
    GPKG.parent.mkdir(parents=True, exist_ok=True)
    if GPKG.exists():
        GPKG.unlink()
    long = []
    for k, y in enumerate(YEARS):
        end = YEARS[k + 1] if k + 1 < len(YEARS) else y + 5
        part = g[["cell_id", "geometry", f"rel_lst_{y}", f"hot_{y}"]].rename(
            columns={f"rel_lst_{y}": "rel_lst", f"hot_{y}": "hot"})
        part["year"] = y
        part["start"] = pd.Timestamp(f"{y}-01-01")
        part["end"] = pd.Timestamp(f"{end}-01-01")
        long.append(part)
    by_year = gpd.GeoDataFrame(pd.concat(long, ignore_index=True), crs=g.crs)
    layers = [("cells", g), ("cells_by_year", by_year), ("metro_stations", st),
              ("station_catchments_800m", catch), ("facilities", fac), ("lakes", lakes)]
    pedestrian = WEB / "walking_catchments.geojson"
    if pedestrian.is_file():
        layers.append(("station_walk_800m", gpd.read_file(pedestrian).to_crs(32643)))
    for name, df in layers:
        df.to_file(GPKG, layer=name, driver="GPKG")
    # Web (EPSG:4326): stations, catchments, lakes as GeoJSON; cells in a compact columnar file
    WEB.mkdir(parents=True, exist_ok=True)
    st.to_crs(4326).to_file(WEB / "stations.geojson", driver="GeoJSON")
    catch.to_crs(4326).to_file(WEB / "catchments.geojson", driver="GeoJSON")
    lakes.to_crs(4326).to_file(WEB / "lakes.geojson", driver="GeoJSON")
    write_web_cells(rows)


WEB_FIELDS = (["area_km2", "cell_id", "row", "col", "hot_years", "persistent", "emerging_2025", "rel_lst_change_2015_2025",
               "n_school", "n_health", "n_bus_stop", "population_2020", "dist_yellow_m", "nearest_yellow",
               "metro_treated", "priority_score", "priority_rank", "indicative_cooling_c", "ndvi_gain_needed",
               "bldg_presence_2023", "bldg_height_m_2023"]
              + [f"{v}_{y}" for y in YEARS for v in ("lst_c", "rel_lst", "ndvi", "ndbi", "ndwi", "gi_z", "hot")])


def write_dashboard_analysis(cells, facilities, cool, pr):
    """Export point locations on the analysis grid and weighted shortlist scores."""
    from pyproj import Transformer
    from .data import CELL_M, ORIGIN_X, ORIGIN_Y

    transform = Transformer.from_crs(4326, 32643, always_xy=True)
    grid = dict(zip(zip(cells.row, cells.col), cells.cell_id))
    points = []
    with facilities.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            lon, lat = float(row["lon"]), float(row["lat"])
            x, y = transform.transform(lon, lat)
            cell = grid.get((int((ORIGIN_Y-y)//CELL_M), int((x-ORIGIN_X)//CELL_M)))
            if cell is not None and row["group"] in exposure.GROUPS:
                points.append([lon, lat, row["group"], str(cell)])
    contributions = {
        str(cells.cell_id[i]): {k: _r(np.nan_to_num(pr["terms"][k][i]) * w, 5)
                                for k, w in pr["weights"].items()}
        for i in np.flatnonzero(pr["eligible"])
    }
    payload = {"facilities": points, "cooling": cool["years"], "scores": contributions}
    (WEB / "analysis.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


def write_web_cells(rows: list[dict]) -> None:
    """Columnar JSON + lattice node coordinates; the browser builds 300 m squares from row/col."""
    from pyproj import Transformer

    from .data import CELL_M, ORIGIN_X, ORIGIN_Y
    t = Transformer.from_crs(32643, 4326, always_xy=True)
    nr, nc = max(r["row"] for r in rows) + 2, max(r["col"] for r in rows) + 2
    xs = ORIGIN_X + np.arange(nc) * CELL_M
    ys = ORIGIN_Y - np.arange(nr) * CELL_M
    X, Y = np.meshgrid(xs, ys)
    lon, lat = t.transform(X, Y)
    cols = {f: [r.get(f) for r in rows] for f in WEB_FIELDS}
    payload = {"crs_note": "node[r][c] = lattice corner; cell (row,col) spans nodes r..r+1, c..c+1",
               "node_lon": np.round(lon, 6).tolist(), "node_lat": np.round(lat, 6).tolist(),
               "years": list(YEARS), "n": len(rows), "columns": cols}
    (WEB / "cells.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--permutations", type=int, default=999)
    ap.add_argument("--stations", type=Path, default=DATA / "metro_stations.csv")
    ap.add_argument("--facilities", type=Path, default=DATA / "osm_facilities.csv")
    ap.add_argument("--lakes", type=Path, default=DATA / "osm_water.geojson")
    ap.add_argument("--context", type=Path, default=DATA / "context_per_cell.csv",
                    help="optional per-cell building metrics or legacy population CSV")
    ap.add_argument("--population-manifest", type=Path,
                    help="native GHS-POP manifest (defaults to the prepared crop when present)")
    ap.add_argument("--no-spatial", action="store_true", help="skip GeoPackage / web export")
    a = ap.parse_args(argv)

    cells = load_cells()
    rel = relative(load_thermal(cells))
    hs = hotspots.run(cells, rel, permutations=a.permutations)
    stations = metro.load_stations(a.stations)
    metro_out, assign = metro.run(cells, rel, stations)
    fac = exposure.facility_counts(cells, a.facilities)
    population_manifest = a.population_manifest
    if population_manifest is None and POPULATION_MANIFEST.is_file():
        population_manifest = POPULATION_MANIFEST
    population_source = None
    if population_manifest is None:
        pop = exposure.load_population(cells, a.context)
    else:
        pop, population_source = exposure.native_population(cells, population_manifest)
    ctx = vertical.load(cells, a.context)
    pr = priority.run(rel, hs, fac, pop)
    cool = cooling.run(cells, rel)
    expo = exposure.run(cells, hs, fac, pop)
    if population_source is not None:
        expo["population_source"] = population_source
    vert = vertical.run(rel, ctx)
    context_metadata = a.context.with_suffix(".json")
    if ctx and context_metadata.is_file():
        from analysis.change.grid import fingerprint

        source = json.loads(context_metadata.read_text(encoding="utf-8"))
        if source.get("context_sha256") != fingerprint(a.context):
            raise ValueError("Building context checksum mismatch")
        vert["source"] = source
    back = hotspots.backtest(rel, hs)
    budgets = priority.budget_table(pr, cells.area_km2)

    sett = priority.settled(rel, fac, pop)
    rows = cell_table(cells, rel, hs, pr, fac, assign, pop, ctx)
    write_csv(OUT / "cells_heatrisk.csv", rows)
    write_csv(OUT / "priority_budget.csv", budgets)
    jdump(OUT / "metro.json", metro_out)
    jdump(OUT / "cooling.json", cool)
    jdump(OUT / "exposure.json", expo)
    jdump(OUT / "vertical.json", vert)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()
    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),  # noqa: UP017  (Python 3.10)
        "code_commit": commit or None,
        "inputs": {"thermal_release": THERMAL.name, "thermal_release_commit": release_meta().get("producing_commit"),
                   "lattice": str(CELLS_GPKG.relative_to(ROOT)), "stations": str(a.stations.relative_to(ROOT)),
                   "facilities": str(a.facilities.relative_to(ROOT)),
                   "context": str(a.context.relative_to(ROOT)) if a.context.exists() else "not_available"},
        "cells": len(cells),
        "hotspots": {"permutations": a.permutations,
                     "hot_cells_by_year": {str(y): int(hs["annual"][y]["hot"].sum()) for y in YEARS},
                     "persistent_cells": int(hs["persistent"].sum()), "emerging_2025_cells": int(hs["emerging"].sum()),
                     "backtest": back,
                     "note": "Gi* on thermal v2 cell means; not the issue #9 rerun"},
        "metro": {k: metro_out[k] for k in ("treated_cells", "control_pool_cells", "contrasts", "distance_gradient", "per_station_2015_2025", "balance_2015")},
        "cooling": {y: {k: {kk: v.get(kk) for kk in ("n_source_cells", "adjacent_minus_far_c", "reach_m_within_0p25c_of_far_field")}
                        for k, v in d.items()} for y, d in cool["years"].items()},
        "settlement_heat_contrast": {
            "definition": "settled = >=1 OSM facility or top-quartile NDBI 2025 (or >=500 residents if population available)",
            "settled_cells": int(sett.sum()),
            "mean_rel_lst_settled_minus_other_c": {str(y): float(np.nanmean(rel[f"rel_lst_{y}"][sett]) - np.nanmean(rel[f"rel_lst_{y}"][~sett])) for y in YEARS},
            "share_of_persistent_hotspots_in_settled_cells": float(sett[hs["persistent"]].mean()) if hs["persistent"].any() else None},
        "exposure": expo["zones"], "exposure_population": expo["population"],
        "exposure_population_source": population_source,
        "annual_hotspot_population_2020": expo.get("annual_hotspot_population_2020"),
        "priority": {"weights": pr["weights"], "target_ndvi": pr["target_ndvi"], "exposure_basis": pr["exposure_basis"],
                     "eligible_cells": pr["eligible_cells"], "ndvi_slope_c_per_unit": pr["model"]["coef"]["ndvi"], "model_r2": pr["model"]["r2"],
                     "budgets": budgets},
        "vertical": vert.get("status"),
        "caveats": [
            "LST compared across years as relative LST (cell minus corridor median) because composites differ.",
            "Jan–Apr 2025 imagery precedes the Yellow Line opening (10 Aug 2025): metro estimates describe construction-period change.",
            "OSM facility counts are lower bounds; OSM data © OpenStreetMap contributors (ODbL).",
            "Indicative cooling is a cross-sectional association, not a causal effect.",
            "Land cover (LULC v8) is not used: its class marginals are implausible (see docs/acceptance).",
        ],
    }
    post_opening = OUT / "metro_post_opening.json"
    if post_opening.is_file():
        post = json.loads(post_opening.read_text(encoding="utf-8"))
        summary["metro_post_opening"] = {"status": post["status"], **post["coverage_sensitivity"]["0.8"]}
    height_model = vert.get("rel_lst_2025", {})
    if "model_B" in height_model:
        summary["building_association"] = {"cells": height_model["model_B"]["n"],
                                           "r2_gain": height_model["r2_gain"]}
    jdump(OUT / "summary.json", summary)
    if not a.no_spatial:
        write_spatial(rows, stations, a.lakes, a.facilities)
        write_dashboard_analysis(cells, a.facilities, cool, pr)
        jdump(WEB / "summary.json", summary)
    print(json.dumps(summary["hotspots"], indent=1))


if __name__ == "__main__":
    main()
