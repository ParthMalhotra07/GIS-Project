"""Spatial validation and rank metrics shared by historical backtests."""

from hashlib import sha256
import math

import numpy as np
from scipy.spatial import cKDTree
from sklearn.metrics import average_precision_score, precision_recall_curve
from sklearn.model_selection import GroupKFold


def validate_cutoff(feature_years, baseline_year):
    if any(not values or any(type(year) is not int or year > baseline_year for year in values)
           for values in feature_years.values()):
        raise ValueError(f"Future or missing feature provenance for {baseline_year}")


def holdout_blocks(blocks, seed, every):
    """Select complete blocks without consulting any outcomes."""
    ordered = sorted(set(blocks),
                     key=lambda block: sha256(f"{seed}:{block}".encode()).hexdigest())
    return set(ordered[::every]) if len(ordered) > 1 else set()


def separated(points, keep, avoid, buffer_m):
    if not len(keep) or not len(avoid) or buffer_m == 0:
        return keep
    distance, _ = cKDTree(points[avoid]).query(points[keep])
    return keep[distance > buffer_m]


def check_spatial_split(train, validation, groups, points, buffer_m):
    if set(groups[train]).intersection(groups[validation]):
        raise ValueError("Spatial group leakage between training and validation")
    if len(separated(points, train, validation, buffer_m)) != len(train):
        raise ValueError("Training locations breach the geographic validation buffer")


def blocked_folds(points, groups, labels, config):
    folds = config["cv_folds"]
    if len(set(groups)) < folds:
        return [], "insufficient_training_blocks"
    result = []
    reason = None
    for train, validation in GroupKFold(n_splits=folds).split(points, labels, groups):
        # Remove training cells whose feature neighborhoods could overlap a
        # validation cell's neighborhood.
        train = separated(points, train, validation, config["validation_buffer_m"])
        check_spatial_split(train, validation, groups, points, config["validation_buffer_m"])
        counts = [np.bincount(labels[part], minlength=2).tolist() for part in (train, validation)]
        if any(min(part) < config["minimum_class_per_fold"] for part in counts):
            reason = "insufficient_classes_after_spatial_buffer"
        result.append((train, validation, counts))
    return result, reason


def ranking_metrics(rows, score):
    """Top-decile ranks use the same cohort and stable cell IDs for all methods."""
    ordered = sorted(rows, key=lambda row: (-row[score], row["cell_id"]))
    labels = np.array([row["observed_outcome"] for row in ordered], dtype=int)
    scores = [row[score] for row in ordered]
    total = int(labels.sum())
    n = len(labels)
    k = math.ceil(n / 10)
    result = {
        "n": n, "positives": total, "prevalence": total/n if n else None, "top_decile_n": k,
        "average_precision": None, "top_decile_capture": None, "precision_at_top_decile": None,
        "status": "empty_cohort" if not n else "no_positive_outcomes" if not total else "evaluated",
        "precision_recall": None,
    }
    if total:
        precision, recall, thresholds = precision_recall_curve(labels, scores)
        result.update(average_precision=float(average_precision_score(labels, scores)),
                      top_decile_capture=int(labels[:k].sum()) / total,
                      precision_at_top_decile=int(labels[:k].sum()) / k,
                      precision_recall={"precision": precision.tolist(), "recall": recall.tolist(),
                                        "thresholds": thresholds.tolist()})
    return result


def block_ap_interval(rows, score, minimum_blocks, replicates, seed):
    by_block = {}
    for row in rows:
        by_block.setdefault(row["spatial_block"], []).append(row)
    blocks = sorted(by_block)
    if len(blocks) < minimum_blocks or not replicates:
        return {"interval_95": None, "blocks": len(blocks), "usable_replicates": 0}
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(replicates):
        sampled = rng.integers(0, len(blocks), len(blocks))
        selected = [row for b in sampled for row in by_block[blocks[b]]]
        labels = [row["observed_outcome"] for row in selected]
        if len(set(labels)) == 2:
            values.append(average_precision_score(labels, [row[score] for row in selected]))
    enough = len(values) >= max(100, math.ceil(0.8 * replicates))
    return {"interval_95": np.quantile(values, [.025, .975]).tolist() if enough else None,
            "blocks": len(blocks), "usable_replicates": len(values)}
