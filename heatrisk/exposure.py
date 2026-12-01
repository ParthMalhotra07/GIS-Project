"""Who and what sits inside persistent and emerging heat hotspots.

Facilities come from OpenStreetMap (© OpenStreetMap contributors, ODbL), fetched with
Overpass for the corridor bounding box: schools/colleges/kindergartens, hospitals/clinics/
doctors and bus stops. OSM completeness varies by area, so counts are lower bounds.

Population is optional: ``gee/heatrisk/export_context.py`` writes per-cell GHS-POP 2020
totals (``population_2020``). Without it, population exposure is reported as not run.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
from pyproj import Transformer

from .data import CELL_M, ORIGIN_X, ORIGIN_Y, Cells

GROUPS = ("school", "health", "bus_stop")


def facility_counts(cells: Cells, path: Path) -> dict[str, np.ndarray]:
    t = Transformer.from_crs(4326, 32643, always_xy=True)
    lookup = {(r, c): i for i, (r, c) in enumerate(zip(cells.row, cells.col, strict=True))}
    out = {g: np.zeros(len(cells), int) for g in GROUPS}
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["group"] not in out:
                continue
            x, y = t.transform(float(r["lon"]), float(r["lat"]))
            key = (int((ORIGIN_Y - y) // CELL_M), int((x - ORIGIN_X) // CELL_M))
            i = lookup.get(key)
            if i is not None:
                out[r["group"]][i] += 1
    return out


def load_population(cells: Cells, path: Path | None) -> np.ndarray | None:
    if path is None or not path.exists():
        return None
    idx = cells.index()
    pop = np.full(len(cells), np.nan)
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["cell_id"] in idx and r.get("population_2020") not in ("", None):
                pop[idx[r["cell_id"]]] = float(r["population_2020"])
    return pop


def run(cells: Cells, hs: dict, fac: dict[str, np.ndarray], pop: np.ndarray | None) -> dict:
    zones = {"persistent_hotspot": hs["persistent"], "emerging_2025_hotspot": hs["emerging"],
             "hot_2025": hs["annual"][2025]["hot"]}
    out = {"source": __doc__.strip().splitlines()[2:5], "zones": {}}
    for name, m in zones.items():
        rec = {"cells": int(m.sum()), "area_km2": float(cells.area_km2[m].sum())}
        for g, v in fac.items():
            rec[f"{g}_count"] = int(v[m].sum())
            rec[f"{g}_share_of_corridor"] = float(v[m].sum() / max(v.sum(), 1))
        if pop is not None:
            rec["population_2020"] = float(np.nansum(pop[m]))
            rec["population_share"] = float(np.nansum(pop[m]) / np.nansum(pop))
        out["zones"][name] = rec
    out["corridor_totals"] = {g: int(v.sum()) for g, v in fac.items()}
    out["population"] = "ghs_pop_2020_per_cell" if pop is not None else "not_run_needs_gee_export"
    return out
