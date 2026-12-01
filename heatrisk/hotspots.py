"""Annual Gi* hotspots, persistence, emerging hotspots and a simple backtest on thermal v2 cell means.

Reuses ``analysis.change.hotspots.infer_year`` / ``persistence`` read-only (binary Queen
Gi*, conditional permutations, BH-adjusted upper tail at alpha 0.05, persistent = hot in
>= 3 of 5 years). Inputs differ from the archived Phase 3 run: per-cell means come from
the thermal v2 release (shared_contract_v2 stacks, joint-valid pixels, historic 50%
threshold already applied there). This is NOT the issue #9 rerun.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import YEARS
from .data import CELLS_GPKG, Cells


def features(path: Path = CELLS_GPKG) -> list[dict]:
    import geopandas as gpd
    g = gpd.read_file(path).sort_values("cell_id")
    return [{"type": "Feature", "geometry": geom.__geo_interface__, "properties": {"cell_id": cid}}
            for cid, geom in zip(g.cell_id, g.geometry, strict=True)]


def run(cells: Cells, thermal: dict, *, permutations: int = 999, seed: int = 42, feats=None) -> dict:
    from analysis.change.hotspots import celsius_to_kelvin, infer_year, persistence
    feats = feats if feats is not None else features()
    idx = cells.index()
    annual, all_rows = {}, []
    for year in YEARS:
        lst = thermal[f"lst_c_{year}"]
        rows = [{"year": year, "cell_id": cid, "coverage_eligible": bool(np.isfinite(v)),
                     "mean_k": celsius_to_kelvin(v) if np.isfinite(v) else None, "test_valid": False,
                     "inference_status": "not_tested", "inference_reason": "" if np.isfinite(v) else "no_valid_lst",
                     "g_observed": None, "z": None, "p_upper": None, "q_bh": None, "hot": None, "exceedance_count": None}
                for cid, v in zip(cells.cell_id, lst, strict=True)]
        res, _audit, _ = infer_year(rows, feats, permutations=permutations, seed=seed)
        z = np.full(len(cells), np.nan)
        q = np.full(len(cells), np.nan)
        hot = np.zeros(len(cells), bool)
        for r in res:
            i = idx[r["cell_id"]]
            if r["z"] is not None:
                z[i], q[i] = r["z"], r["q_bh"]
            hot[i] = r["hot"] is True
        annual[year] = {"z": z, "q": q, "hot": hot}
        all_rows.extend(res)
    pers = {p["cell_id"]: p for p in persistence(all_rows, list(cells.cell_id), years=YEARS)}
    hot_years = np.array([pers[c]["hot_years"] for c in cells.cell_id])
    persistent = np.array([pers[c]["persistent"] is True for c in cells.cell_id])
    earlier = sum(annual[y]["hot"].astype(int) for y in YEARS[:-1])
    emerging = annual[YEARS[-1]]["hot"] & (earlier <= 1)
    return {"annual": annual, "hot_years": hot_years, "persistent": persistent, "emerging": emerging,
            "permutations": permutations, "seed": seed}


def auc(score: np.ndarray, label: np.ndarray) -> float:
    """Rank-based ROC AUC (Mann–Whitney), ties averaged."""
    from scipy.stats import rankdata
    ok = np.isfinite(score)
    s, y = score[ok], label[ok].astype(bool)
    n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(s)
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def backtest(rel: dict, hs: dict) -> dict:
    """Do 2015 and 2020 conditions anticipate hotspots that are new by 2025?

    Population: cells not hot in 2015 or 2020. Positive: hot in 2025.
    Scores: relative LST 2020, its 2015->2020 change, and NDVI 2020 (negated).
    """
    pop = ~(hs["annual"][2015]["hot"] | hs["annual"][2020]["hot"])
    lab = hs["annual"][2025]["hot"][pop]
    out = {"population_cells": int(pop.sum()), "new_2025_hotspots": int(lab.sum())}
    for name, score in {"rel_lst_2020": rel["rel_lst_2020"],
                        "rel_lst_change_2015_2020": rel["rel_lst_2020"] - rel["rel_lst_2015"],
                        "low_ndvi_2020": -rel["ndvi_2020"]}.items():
        out[f"auc_{name}"] = auc(score[pop], lab)
    return out
