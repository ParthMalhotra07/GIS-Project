#!/usr/bin/env python3
"""Design-based accuracy estimates for LULC v8 from the map-blind SRS sample.

Inputs (results/lulc/release/lulc_v8/accuracy_reference_v1/):
  reference_interpretation.csv  AI-assisted reference labels (one row per ref_id and year)
  map_classes.csv               map classes at each ref_id, extracted AFTER interpretation
                                (extract_map_classes_code_editor.js); absent until run.

Estimator: simple random sampling, so cell proportions p_ij = n_ij / n over usable
points. Overall accuracy SE uses the binomial form with finite-population
correction; user's accuracy uses the binomial within each map row; producer's
accuracy and all 95% intervals use a seeded nonparametric bootstrap of points.
Class metrics are reported only with at least MIN_SUPPORT points in the
relevant row/column; otherwise they are marked insufficient_support.

All reference labels are AI-assisted interpretations, not human review or
verified ground truth, so these are agreement-with-AI-reference estimates.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "results/lulc/release/lulc_v8/accuracy_reference_v1"
CLASSES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}
NAME_TO_CODE = {v: k for k, v in CLASSES.items()}
MAP_COLUMN = {2020: "lulc_2020", 2025: "lulc_2025_primary"}
FRAME_SIZE = 1_202_707
MIN_SUPPORT = 20
BOOT = 2000
SEED = 20261201


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def usable(row: dict) -> bool:
    return row["reference_status"] == "interpreted" and row["ref_class"] in NAME_TO_CODE


def metrics(pairs: np.ndarray) -> dict:
    """pairs: (n, 2) array of (map_code, ref_code)."""
    n = len(pairs)
    cm = np.zeros((4, 4), int)
    for m, r in pairs:
        cm[m - 1, r - 1] += 1
    oa = np.trace(cm) / n
    rows, cols = cm.sum(1), cm.sum(0)
    ua = {CLASSES[i + 1]: (cm[i, i] / rows[i] if rows[i] else None) for i in range(4)}
    pa = {CLASSES[i + 1]: (cm[i, i] / cols[i] if cols[i] else None) for i in range(4)}
    return {"n": n, "confusion_counts_map_rows_ref_cols": cm.tolist(), "overall_accuracy": oa,
            "users_accuracy": ua, "producers_accuracy": pa,
            "map_row_support": {CLASSES[i + 1]: int(rows[i]) for i in range(4)},
            "reference_column_support": {CLASSES[i + 1]: int(cols[i]) for i in range(4)}}


def estimate(pairs: np.ndarray, seed: int = SEED) -> dict:
    base = metrics(pairs)
    n = base["n"]
    fpc = 1 - n / FRAME_SIZE
    oa = base["overall_accuracy"]
    base["overall_accuracy_se"] = math.sqrt(fpc * oa * (1 - oa) / (n - 1)) if n > 1 else None
    rng = np.random.default_rng(seed)
    boots = [metrics(pairs[rng.integers(0, n, n)]) for _ in range(BOOT)]

    def ci(values):
        values = [v for v in values if v is not None]
        return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))] if values else None

    base["overall_accuracy_ci95_bootstrap"] = ci([b["overall_accuracy"] for b in boots])
    for kind, support in (("users_accuracy", "map_row_support"), ("producers_accuracy", "reference_column_support")):
        out = {}
        for name, value in base[kind].items():
            k = base[support][name]
            if k < MIN_SUPPORT:
                out[name] = {"status": "insufficient_support", "support": k, "point_estimate": value}
                continue
            entry = {"status": "estimated", "support": k, "estimate": value,
                     "ci95_bootstrap": ci([b[kind][name] for b in boots])}
            if kind == "users_accuracy":
                entry["se_binomial"] = math.sqrt(value * (1 - value) / (k - 1))
            out[name] = entry
        base[kind] = out
    base["area_proportion_map"] = {k: v / n for k, v in base["map_row_support"].items()}
    base["area_proportion_reference"] = {k: v / n for k, v in base["reference_column_support"].items()}
    return base


# Mapped class fractions on valid support, from results/lulc/release/lulc_v8/manifest.csv.
MAP_FRACTIONS = {
    2020: {"built-up": 0.8572877683425806, "vegetation": 0.13524906731232128,
           "agriculture/barren": 0.0, "water": 0.007463164345098183},
    2025: {"built-up": 0.07516045055030028, "vegetation": 0.9112834630545927,
           "agriculture/barren": 0.013556086395107038, "water": 0.0},
}


def reference_composition(rows: list[dict]) -> dict:
    """SRS estimate of corridor class shares from usable reference labels (no map needed)."""
    use = [r for r in rows if usable(r)]
    n = len(use)
    fpc = 1 - n / FRAME_SIZE
    out = {}
    for name in CLASSES.values():
        p = sum(r["ref_class"] == name for r in use) / n
        se = math.sqrt(fpc * p * (1 - p) / (n - 1))
        out[name] = {"proportion": p, "se": se, "ci95": [max(0.0, p - 1.96 * se), min(1.0, p + 1.96 * se)]}
    return {"n": n, "classes": out}


def oa_upper_bound(map_fractions: dict, composition: dict) -> dict:
    """Agreement cannot exceed sum_k min(map share, reference share).

    A point bound implied by the class shares alone, before map classes are
    attached. It inherits the sampling error of the reference shares and is
    not an accuracy estimate.
    """
    point = sum(min(map_fractions[k], v["proportion"]) for k, v in composition["classes"].items())
    return {"point": point, "note": "upper bound implied by class shares; not an accuracy estimate"}


def main() -> None:
    interp = read(DIR / "reference_interpretation.csv")
    map_path = DIR / "map_classes.csv"
    out = {"label": "AI-assisted reference interpretation; not human review or verified ground truth",
           "design": "map-blind SRS without replacement", "min_support": MIN_SUPPORT, "years": {}}
    maps = {r["ref_id"]: r for r in read(map_path)} if map_path.exists() else None
    for year in (2020, 2025):
        rows = [r for r in interp if int(r["year"]) == year]
        use = [r for r in rows if usable(r)]
        record = {"sampled": len(rows), "usable": len(use),
                  "excluded": {s: sum(r["reference_status"] == s for r in rows)
                               for s in sorted({r["reference_status"] for r in rows}) if s != "interpreted"},
                  "excluded_unclear": sum(r["reference_status"] == "interpreted" and r["ref_class"] not in NAME_TO_CODE
                                          for r in rows)}
        record["reference_composition"] = reference_composition(rows)
        record["mapped_fractions_valid_support"] = MAP_FRACTIONS[year]
        record["overall_accuracy_upper_bound_from_marginals"] = oa_upper_bound(
            MAP_FRACTIONS[year], record["reference_composition"])
        if maps is None:
            record["status"] = "blocked_map_classes_not_extracted"
        else:
            pairs = np.array([(int(maps[r["ref_id"]][MAP_COLUMN[year]]), NAME_TO_CODE[r["ref_class"]])
                              for r in use if int(maps[r["ref_id"]][MAP_COLUMN[year]]) in CLASSES])
            record.update(estimate(pairs))
            record["status"] = "estimated_ai_assisted_reference"
        out["years"][str(year)] = record
    for year in (2005, 2010, 2015):
        out["years"][str(year)] = {"status": "not_evaluated_insufficient_dated_reference_imagery"}
    (DIR / "accuracy_estimates.json").write_text(json.dumps(out, indent=2, default=float) + "\n", encoding="utf-8")
    print(json.dumps({y: v.get("status") for y, v in out["years"].items()}, indent=2))


if __name__ == "__main__":
    main()
