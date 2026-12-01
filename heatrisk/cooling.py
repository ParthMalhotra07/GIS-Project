"""Cooling reach of water bodies and dense vegetation, from the project's own 300 m cells.

Water cells: NDWI > 0 and NDVI < 0.3 in that year. Dense-green cells: NDVI in the top
decile for that year. For every other cell, the distance from its centroid to the nearest
source-cell centroid is binned; the profile of relative LST by distance band shows how far
the cooling reaches. Distances are centroid-to-centroid on a 300 m lattice, so the first
band (300 m) means "adjacent cell". Profiles are descriptive; neighbouring cells are
spatially autocorrelated, so no significance is claimed.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from . import YEARS
from .data import Cells

BANDS = np.arange(300, 3301, 300)  # upper edges, metres


def sources(rel: dict, year: int) -> dict[str, np.ndarray]:
    ndvi, ndwi = rel[f"ndvi_{year}"], rel[f"ndwi_{year}"]
    water = (ndwi > 0) & (ndvi < 0.3)
    green = (ndvi >= np.nanpercentile(ndvi, 90)) & ~water
    return {"water": water, "green": green}


def profile(cells: Cells, rel: dict, src: np.ndarray, year: int) -> dict:
    lst = rel[f"rel_lst_{year}"]
    pts = np.column_stack([cells.x, cells.y])
    if src.sum() == 0:
        return {"n_source_cells": 0}
    d, _ = cKDTree(pts[src]).query(pts)
    target = ~src & np.isfinite(lst)
    bands = []
    lo = 0
    for hi in BANDS:
        m = target & (d > lo) & (d <= hi + 1e-6)
        bands.append({"upper_m": int(hi), "n": int(m.sum()),
                      "mean_rel_lst": float(np.nanmean(lst[m])) if m.any() else None})
        lo = hi
    far = target & (d > 2100) & (d <= 3300)
    far_mean = float(np.nanmean(lst[far])) if far.any() else None
    reach = None
    if far_mean is not None:
        for b in bands:
            if b["mean_rel_lst"] is not None and b["mean_rel_lst"] >= far_mean - 0.25:
                reach = b["upper_m"]
                break
    first = bands[0]["mean_rel_lst"]
    return {"n_source_cells": int(src.sum()), "source_mean_rel_lst": float(np.nanmean(lst[src])),
            "bands": bands, "far_field_mean_rel_lst_2100_3300m": far_mean,
            "adjacent_minus_far_c": (first - far_mean) if (first is not None and far_mean is not None) else None,
            "reach_m_within_0p25c_of_far_field": reach}


def run(cells: Cells, rel: dict) -> dict:
    out = {"definition": __doc__.strip().splitlines()[2:7], "years": {}}
    for y in YEARS:
        s = sources(rel, y)
        out["years"][str(y)] = {k: profile(cells, rel, v, y) for k, v in s.items()}
    return out
