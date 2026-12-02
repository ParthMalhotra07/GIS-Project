"""Vertical vs outward growth: does building height/volume explain LST beyond built-up footprint?

Needs per-cell building metrics from Google Open Buildings 2.5D Temporal. Presence is
mean building-confidence and serves as a footprint proxy. Height averages building-like pixels.

Models (relative LST 2025 and its 2015->2025 change; HC1 SEs, spatially autocorrelated
cells so treat SEs as optimistic):
  A: rel_LST ~ presence + NDVI
  B: rel_LST ~ presence + mean height + NDVI
Both models use identical rows so the in-sample R² difference is comparable.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from .data import Cells
from .metrics import ols


def load(cells: Cells, path: Path | None) -> dict[str, np.ndarray] | None:
    if path is None or not path.exists():
        return None
    idx = cells.index()
    cols: dict[str, np.ndarray] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        for name in rd.fieldnames or []:
            if name.startswith("bldg_"):
                cols[name] = np.full(len(cells), np.nan)
        for r in rd:
            i = idx.get(r["cell_id"])
            if i is None:
                continue
            for name, arr in cols.items():
                if r[name] not in ("", None):
                    arr[i] = float(r[name])
    return cols


def run(rel: dict, b: dict[str, np.ndarray] | None, year: int = 2023) -> dict:
    required = (f"bldg_presence_{year}", f"bldg_height_m_{year}")
    if b is None or not any(k in b for k in required):
        return {"status": "not_run_needs_open_buildings_export", "doc": __doc__.strip()}
    if not all(k in b for k in required):
        return {"status": "not_run_incomplete_open_buildings_export", "missing": sorted(set(required) - b.keys())}
    pres, height = (b[k] for k in required)
    if np.any((pres < 0) | (pres > 1) | (height < 0)):
        raise ValueError("Building presence must be in [0, 1] and height must be nonnegative")
    change = rel["rel_lst_2025"] - rel["rel_lst_2015"]
    ndvi = rel["ndvi_2025"]
    design = np.column_stack([pres, height, ndvi])
    out = {"status": "run", "building_year": year, "review_status": "pending",
           "design": __doc__.strip()}
    for label, y in (("rel_lst_2025", rel["rel_lst_2025"]), ("rel_lst_change_2015_2025", change)):
        ok = np.isfinite(y) & np.all(np.isfinite(design), axis=1)
        bm = fit(y[ok], design[ok], ["presence", "height_m", "ndvi"])
        if bm is None:
            out[label] = {"status": "insufficient_model_support", "n": int(ok.sum())}
            out["status"] = "incomplete_model_support"
            continue
        a = ols(y[ok], design[ok][:, [0, 2]], ["presence", "ndvi"])
        out[label] = {"model_A": a, "model_B": bm, "r2_gain": bm["r2"] - a["r2"]}
    if year > 2016 and {"bldg_presence_2016", "bldg_height_m_2016"} <= b.keys():
        growth = np.column_stack([pres - b["bldg_presence_2016"], height - b["bldg_height_m_2016"]])
        both = np.isfinite(change) & np.all(np.isfinite(growth), axis=1)
        both_model = fit(change[both], growth[both], ["d_presence", "d_height_m"])
        out[f"growth_2016_{year}"] = both_model or {"status": "insufficient_model_support"}
        out["growth_support"] = {
            "presence_only_model": fit(change, growth[:, :1], ["d_presence"]),
            "presence_only_model_same_cells_as_height": fit(change[both], growth[both, :1], ["d_presence"]),
            "note": "The joint change model uses cells with height observations at both endpoints. "
                    "The full presence-only model also includes cells outside that cohort.",
        }
    return out


def fit(y: np.ndarray, predictors: np.ndarray, names: list[str]) -> dict | None:
    ok = np.isfinite(y) & np.all(np.isfinite(predictors), axis=1)
    y, predictors = y[ok], predictors[ok]
    design = np.column_stack([np.ones(len(y)), predictors])
    if len(y) <= design.shape[1] or np.ptp(y) == 0 or np.linalg.matrix_rank(design) < design.shape[1]:
        return None
    return ols(y, predictors, names)
