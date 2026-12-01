"""Did cells near Yellow Line stations warm faster than comparable cells away from metro lines?

Design (difference-in-differences with nearest-neighbour matching):
- Treated: cells whose centroid is within ``TREAT_M`` (800 m, ~10 min walk) of a Yellow Line
  station inside the AOI.
- Control pool: cells 2–8 km from every metro station (any line, open or planned).
- Matching: each treated cell is matched (with replacement) to the ``K`` nearest control cells
  on standardised 2015 relative LST, NDVI and NDBI (pre-construction conditions).
- Outcome: relative LST (cell minus corridor median per year), so composite-level
  differences between years cancel.
- Effect for period a->b = mean over treated of [ΔT_treated - mean ΔT_matched controls].
  2015->2025 is the main contrast (construction began 2017). 2005->2015 is a placebo
  pre-trend check and should be near 0.
- CI: station-cluster bootstrap (treated cells resampled by station).

Timing caveat: the Jan–Apr 2025 composite PRECEDES the line's opening (10 Aug 2025), so the
estimate captures construction-period and station-area development, not metro operation.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

from .data import Cells

TREAT_M = 800.0
CONTROL_MIN_M, CONTROL_MAX_M = 2000.0, 8000.0
K = 5
BOOT = 2000
SEED = 20261201


def load_stations(path: Path) -> list[dict]:
    t = Transformer.from_crs(4326, 32643, always_xy=True)
    out = []
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            x, y = t.transform(float(r["lon"]), float(r["lat"]))
            out.append({**r, "x": x, "y": y, "lines": r["line"].split(";")})
    return out


def assign(cells: Cells, stations: list[dict]) -> dict:
    pts = np.column_stack([cells.x, cells.y])
    yellow = [s for s in stations if "yellow" in s["lines"]]
    ya = np.array([[s["x"], s["y"]] for s in yellow])
    allxy = np.array([[s["x"], s["y"]] for s in stations])
    dy, iy = cKDTree(ya).query(pts)
    dall, _ = cKDTree(allxy).query(pts)
    treated = dy <= TREAT_M
    control = (dall >= CONTROL_MIN_M) & (dall <= CONTROL_MAX_M)
    return {"dist_yellow_m": dy, "nearest_yellow": np.array([yellow[i]["name"] for i in iy]),
            "dist_any_metro_m": dall, "treated": treated, "control": control}


def _match(rel: dict, a: dict, base: int = 2015) -> np.ndarray:
    cov = np.column_stack([rel[f"rel_lst_{base}"], rel[f"ndvi_{base}"], rel[f"ndbi_{base}"]])
    ok = np.all(np.isfinite(cov), axis=1)
    mu, sd = np.nanmean(cov[ok], 0), np.nanstd(cov[ok], 0)
    z = (cov - mu) / sd
    tr = np.where(a["treated"] & ok)[0]
    co = np.where(a["control"] & ok)[0]
    _, j = cKDTree(z[co]).query(z[tr], k=K)
    return tr, co[j]


def did(rel: dict, a: dict, y0: int, y1: int, tr: np.ndarray, matches: np.ndarray) -> np.ndarray:
    d = rel[f"rel_lst_{y1}"] - rel[f"rel_lst_{y0}"]
    return d[tr] - np.nanmean(d[matches], axis=1)


def run(cells: Cells, rel: dict, stations: list[dict]) -> dict:
    a = assign(cells, stations)
    tr, m = _match(rel, a)
    groups = a["nearest_yellow"][tr]
    uniq = np.unique(groups)
    rng = np.random.default_rng(SEED)
    out = {"design": __doc__.strip(), "treat_radius_m": TREAT_M,
           "control_band_m": [CONTROL_MIN_M, CONTROL_MAX_M], "k_matches": K,
           "treated_cells": len(tr), "control_pool_cells": int(a["control"].sum()),
           "stations_with_treated_cells": len(uniq), "balance_2015": {}, "contrasts": {}}
    for v in ("rel_lst", "ndvi", "ndbi"):
        x = rel[f"{v}_2015"]
        out["balance_2015"][v] = {"treated_mean": float(np.nanmean(x[tr])),
                                  "matched_control_mean": float(np.nanmean(x[m])),
                                  "control_pool_mean": float(np.nanmean(x[a["control"]]))}
    for y0, y1, label in ((2005, 2015, "placebo_pre_trend"), (2015, 2020, "construction_early"),
                          (2015, 2025, "main_pre_opening"), (2020, 2025, "construction_late")):
        e = did(rel, a, y0, y1, tr, m)
        est = float(np.nanmean(e))
        boots = []
        for _ in range(BOOT):
            pick = rng.choice(uniq, len(uniq))
            sel = np.concatenate([np.where(groups == g)[0] for g in pick])
            boots.append(np.nanmean(e[sel]))
        out["contrasts"][f"{y0}_{y1}"] = {
            "label": label, "did_rel_lst_c": est,
            "ci95_station_cluster_bootstrap": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
            "treated_mean_change": float(np.nanmean((rel[f"rel_lst_{y1}"] - rel[f"rel_lst_{y0}"])[tr])),
            "matched_control_mean_change": float(np.nanmean((rel[f"rel_lst_{y1}"] - rel[f"rel_lst_{y0}"])[m])),
        }
    per_station = {}
    e = did(rel, a, 2015, 2025, tr, m)
    for g in uniq:
        sel = groups == g
        per_station[str(g)] = {"cells": int(sel.sum()), "did_2015_2025": float(np.nanmean(e[sel]))}
    out["per_station_2015_2025"] = per_station
    # gradient: relative LST change by distance band from Yellow Line stations
    d = rel["rel_lst_2025"] - rel["rel_lst_2015"]
    grad = []
    for lo, hi in ((0, 500), (500, 1000), (1000, 2000), (2000, 4000), (4000, 8000)):
        s = (a["dist_yellow_m"] > lo) & (a["dist_yellow_m"] <= hi) & np.isfinite(d)
        grad.append({"band_m": [lo, hi], "cells": int(s.sum()), "mean_change_rel_lst_2015_2025": float(np.nanmean(d[s]))})
    out["distance_gradient"] = grad
    return out, a
