"""Rank 300 m cells for greening.

Score (each term rescaled to 0–1 by percentile rank across cells):
    0.35 heat       – mean relative LST of 2020 and 2025
    0.20 persistence – hot years out of 5 (Gi*)
    0.25 deficit    – low NDVI 2025
    0.20 exposure   – population 2020 if available, else facility count (schools+health+bus stops)

Indicative cooling if greened: the cross-sectional slope of relative LST on NDVI in 2025,
controlling for NDBI (OLS), times the NDVI gain needed to reach ``TARGET_NDVI``. This is an
association across cells, not a causal effect, and is reported as "indicative".
Only settled cells are eligible: at least one OSM school/health facility/bus stop, or NDBI
2025 in the corridor's top quartile, or (when available) >= 500 residents. Dry-season
hotspots in this corridor are mostly bare farmland and rock, so ranking every cell would
send greening to empty fields. Water cells and cells already at or above the target NDVI
are not eligible. Percentile terms are computed among eligible cells.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import rankdata

from .metrics import ols

WEIGHTS = {"heat": 0.35, "persistence": 0.20, "deficit": 0.25, "exposure": 0.20}
TARGET_NDVI = 0.45


def _pct(x: np.ndarray) -> np.ndarray:
    out = np.full(len(x), np.nan)
    ok = np.isfinite(x)
    out[ok] = (rankdata(x[ok]) - 1) / max(ok.sum() - 1, 1)
    return out


def settled(rel: dict, fac: dict, pop: np.ndarray | None) -> np.ndarray:
    ndbi = rel["ndbi_2025"]
    s = (sum(fac.values()) > 0) | (ndbi >= np.nanpercentile(ndbi, 75))
    if pop is not None:
        s |= np.nan_to_num(pop) >= 500
    return s


def _pct_within(x: np.ndarray, m: np.ndarray) -> np.ndarray:
    out = np.full(len(x), np.nan)
    out[m] = _pct(x[m])
    return out


def run(rel: dict, hs: dict, fac: dict, pop: np.ndarray | None) -> dict:
    heat = np.nanmean(np.column_stack([rel["rel_lst_2020"], rel["rel_lst_2025"]]), axis=1)
    ndvi, ndbi, ndwi = rel["ndvi_2025"], rel["ndbi_2025"], rel["ndwi_2025"]
    exposure = pop if pop is not None else sum(fac.values()).astype(float)
    model = ols(rel["rel_lst_2025"], np.column_stack([ndvi, ndbi]), ["ndvi", "ndbi"])
    slope = model["coef"]["ndvi"]
    gain = np.clip(TARGET_NDVI - ndvi, 0, None)
    water = (ndwi > 0) & (ndvi < 0.3)
    eligible = settled(rel, fac, pop) & (gain > 0) & ~water & np.isfinite(ndvi) & np.isfinite(heat)
    terms = {"heat": _pct_within(heat, eligible), "persistence": hs["hot_years"] / 5.0,
             "deficit": _pct_within(-ndvi, eligible), "exposure": _pct_within(exposure, eligible)}
    score = sum(WEIGHTS[k] * np.nan_to_num(v) for k, v in terms.items())
    cooling = np.where(eligible, -slope * gain, np.nan)
    score = np.where(eligible, score, np.nan)
    # Round before ranking so ties (and ~1e-15 BLAS differences between CPUs) break by cell order,
    # making ranks identical on every machine.
    key = np.round(np.nan_to_num(score, nan=-1.0), 9)
    order = np.lexsort((np.arange(len(score)), -key))
    rank = np.full(len(score), -1)
    rank[order[: eligible.sum()]] = np.arange(1, eligible.sum() + 1)
    return {"score": score, "rank": rank, "terms": terms, "eligible": eligible,
            "indicative_cooling_c": cooling, "ndvi_gain": np.where(eligible, gain, np.nan),
            "model": model, "weights": WEIGHTS, "target_ndvi": TARGET_NDVI,
            "exposure_basis": "population_2020" if pop is not None else "osm_facility_count",
            "eligible_cells": int(eligible.sum())}


def budget_table(pr: dict, area_km2: np.ndarray, budgets=(25, 50, 100, 200, 400)) -> list[dict]:
    rows = []
    for n in budgets:
        sel = (pr["rank"] >= 1) & (pr["rank"] <= n)
        rows.append({"cells": n, "area_km2": float(area_km2[sel].sum()),
                     "mean_indicative_cooling_c": float(np.nanmean(pr["indicative_cooling_c"][sel])),
                     "mean_ndvi_gain": float(np.nanmean(pr["ndvi_gain"][sel]))})
    return rows
