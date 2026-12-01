"""Vertical vs outward growth: does building height/volume explain LST beyond built-up footprint?

Needs per-cell building metrics from Google Open Buildings 2.5D Temporal, produced by
``gee/heatrisk/export_context.py`` (columns ``bldg_presence_YYYY``, ``bldg_height_m_YYYY``,
``bldg_count_YYYY`` for 2016–2023). Without that file this step is reported as not run.

Models (relative LST 2025 and its 2015->2025 change; HC1 SEs, spatially autocorrelated
cells so treat SEs as optimistic):
  A: rel_LST ~ footprint (presence) + NDVI
  B: rel_LST ~ footprint + mean height + NDVI
Height adds explanatory power if its coefficient is clearly positive and R² rises from A to B.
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
    if b is None or f"bldg_height_m_{year}" not in b:
        return {"status": "not_run_needs_open_buildings_export", "doc": __doc__.strip()}
    pres, h = b[f"bldg_presence_{year}"], b[f"bldg_height_m_{year}"]
    out = {"status": "run", "building_year": year}
    for label, y in (("rel_lst_2025", rel["rel_lst_2025"]),
                     ("rel_lst_change_2015_2025", rel["rel_lst_2025"] - rel["rel_lst_2015"])):
        a = ols(y, np.column_stack([pres, rel["ndvi_2025"]]), ["presence", "ndvi"])
        bm = ols(y, np.column_stack([pres, h, rel["ndvi_2025"]]), ["presence", "height_m", "ndvi"])
        out[label] = {"model_A": a, "model_B": bm, "r2_gain": bm["r2"] - a["r2"]}
    if "bldg_height_m_2016" in b:
        dh = h - b["bldg_height_m_2016"]
        dp = pres - b["bldg_presence_2016"]
        out["growth_2016_2023"] = ols(rel["rel_lst_2025"] - rel["rel_lst_2015"],
                                      np.column_stack([dp, dh]), ["d_presence", "d_height_m"])
    return out
