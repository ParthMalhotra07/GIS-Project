"""Shared derived quantities: relative LST and simple robust helpers."""
from __future__ import annotations

import numpy as np

from . import YEARS


def relative(thermal: dict) -> dict:
    """Relative LST = cell LST minus the corridor median for that year (°C).

    Absolute LST differs between composites (season, sensor, atmosphere), so
    comparisons across years use the relative value.
    """
    out = {}
    for y in YEARS:
        lst = thermal[f"lst_c_{y}"]
        out[f"rel_lst_{y}"] = lst - np.nanmedian(lst)
        out[f"ndvi_{y}"] = thermal[f"ndvi_{y}"]
        out[f"ndbi_{y}"] = thermal[f"ndbi_{y}"]
        out[f"ndwi_{y}"] = thermal[f"ndwi_{y}"]
        out[f"lst_c_{y}"] = lst
    return out


def ols(y: np.ndarray, X: np.ndarray, names: list[str]) -> dict:
    """OLS with intercept; returns coefficients, HC1 robust SEs, R² and n (finite rows only)."""
    ok = np.isfinite(y) & np.all(np.isfinite(X), axis=1)
    y, X = y[ok], X[ok]
    A = np.column_stack([np.ones(len(y)), X])
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    resid = y - A @ beta
    n, k = A.shape
    bread = np.linalg.inv(A.T @ A)
    meat = A.T @ (A * (resid**2)[:, None])
    cov = bread @ meat @ bread * n / (n - k)
    se = np.sqrt(np.diag(cov))
    r2 = 1 - (resid @ resid) / ((y - y.mean()) @ (y - y.mean()))
    return {"n": int(n), "r2": float(r2),
            "coef": {nm: float(b) for nm, b in zip(["intercept", *names], beta, strict=True)},
            "se_hc1": {nm: float(s) for nm, s in zip(["intercept", *names], se, strict=True)},
            "note": "HC1 SEs ignore spatial autocorrelation and are too narrow for 300 m cells"}
