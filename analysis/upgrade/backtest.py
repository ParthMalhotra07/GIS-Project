"""Freeze and evaluate spatially blocked historical binary backtests."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path

import joblib
import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from analysis.change.grid import fingerprint

from .exposure import number
from .prediction import (block_ap_interval, blocked_folds, holdout_blocks, ranking_metrics,
                         separated, validate_cutoff)
from .release import read_csv, staged_output, write_csv, write_json

IDENTITY = ("release_id", "grid_id", "is_fixture")
STARTS = (2015, 2020)
MODELS = ("logistic_regression", "random_forest")


@dataclass(frozen=True)
class BacktestSpec:
    feature: str
    prefix: str
    title: str
    baselines: dict
    evidence_fields: tuple
    source_metadata: tuple
    limitations: tuple
    sensitivity: bool = False
    start_evidence: tuple = ()
    historical_evidence: tuple = ()

    @property
    def scores_file(self):
        return f"frozen_{self.prefix}_scores.csv"

    @property
    def freeze_manifest(self):
        return f"{self.prefix}_freeze_manifest.json"

    @property
    def metrics_file(self):
        return f"{self.prefix}_metrics.json"


def manifest_record(path, name):
    return json.loads((path / name).read_text())


def verified_csv(root, manifest, name):
    path = root / name
    if fingerprint(path) != manifest["files"][name]:
        raise ValueError(f"Checksum mismatch for {name}")
    return read_csv(path)


def status_file(output, spec, reasons):
    with staged_output(output) as stage:
        write_json(stage / spec.metrics_file, {
            "feature": spec.feature, "validation_status": "blocked", "unavailable_reasons": reasons,
        })


def write_packets(output, common, history, later, futures, geometry, training_details, outcome_details=None):
    with staged_output(output) as stage:
        train, outcomes = stage / "training", stage / "outcomes"
        train.mkdir()
        outcomes.mkdir()
        write_csv(train / "historical_training.csv", history, list(history[0]))
        write_csv(train / "later_start_features.csv", later, list(later[0]))
        write_csv(outcomes / "outcomes_2025.csv", futures, list(futures[0]))
        write_json(outcomes / "cells.geojson", {"type": "FeatureCollection", "features": geometry})
        for path, role, details in (
            (train, "training_and_start_features", training_details),
            (outcomes, "final_outcomes", {"target_year": 2025, **(outcome_details or {})}),
        ):
            write_json(path / "packet_manifest.json", {
                **common, "role": role, **details, "files": {p.name: fingerprint(p) for p in sorted(path.iterdir())},
            })


def parse_packet_rows(rows, provenance, baseline, *, historical, spec):
    keys = {"cell_id", "start_year", "end_year", "spatial_block", "x_m", "y_m", "start_eligible",
            "start_exclusion_reason", *provenance}
    if historical:
        keys |= {"observed_outcome", "outcome_unavailable_reason", *spec.historical_evidence}
    result = {}
    for row in rows:
        cid = row["cell_id"]
        if (set(row) != keys or not cid or cid in result or not row["spatial_block"]
                or row["start_year"] != str(baseline) or row["end_year"] != str(baseline+5)
                or row["start_eligible"] not in ("True", "False")):
            raise ValueError(f"Invalid schema, period or duplicate cell in feature packet: {cid}")
        if historical and row["observed_outcome"] not in ("", "0", "1"):
            raise ValueError(f"Invalid training outcome for {cid}")
        typed = {**row, **{field: number(row[field]) for field in provenance},
                 "x_m": number(row["x_m"]), "y_m": number(row["y_m"]),
                 "start_eligible": row["start_eligible"] == "True"}
        if (typed["x_m"] is None or typed["y_m"] is None or
                (typed["start_eligible"] and any(typed[field] is None for field, _ in spec.baselines.values()))):
            raise ValueError(f"Incomplete eligible feature row for {cid}")
        result[cid] = typed
    if not result:
        raise ValueError("Feature packet is empty")
    return result


def estimators(seed):
    def imputer():
        return SimpleImputer(strategy="median", keep_empty_features=True, add_indicator=True)

    return {
        "logistic_regression": [(f"C={c}", make_pipeline(
            imputer(), StandardScaler(), LogisticRegression(C=c, class_weight="balanced", random_state=seed)
        )) for c in (.1, 1.0, 10.0)],
        "random_forest": [(f"min_samples_leaf={leaf}", make_pipeline(
            imputer(), RandomForestClassifier(n_estimators=100, min_samples_leaf=leaf,
                                              class_weight="balanced", n_jobs=1, random_state=seed)
        )) for leaf in (3, 10, 20)],
    }


def train_models(data, labels, folds, seed):
    """Fit all transforms inside each spatial fold and refit only on training data."""
    fitted, tuning = {}, {}
    for method, options in estimators(seed).items():
        trials, trained = [], []
        for name, pipeline in options:
            scores = []
            for train, validation, _ in folds:
                pipeline.fit(data[train], labels[train])
                scores.append(float(average_precision_score(labels[validation],
                                                             pipeline.predict_proba(data[validation])[:, 1])))
            trials.append({"parameters": name, "fold_average_precision": scores,
                           "mean_average_precision": float(np.mean(scores))})
            trained.append(pipeline)
        best = max(range(len(trials)), key=lambda i: trials[i]["mean_average_precision"])
        fitted[method] = trained[best].fit(data, labels)
        tuning[method] = {"chosen": trials[best]["parameters"], "trials": trials}
    return fitted, tuning


def freeze_backtest(packet, output, spec, validate_config, validate_provenance):
    path = packet / "packet_manifest.json"
    if not path.is_file():
        status_file(output, spec, ["missing_historical_training_packet"])
        return
    manifest = manifest_record(packet, path.name)
    if manifest["role"] != "training_and_start_features" or manifest["feature"] != spec.feature:
        raise ValueError("Expected the historical packet without final outcomes")
    config = manifest["config"]
    validate_config(config)
    provenance = manifest["feature_provenance"]
    for b in STARTS:
        validate_cutoff(provenance[str(b)], b)
        validate_provenance(b, provenance[str(b)])
    if set(provenance["2015"]) != set(provenance["2020"]):
        raise ValueError("Historical and later features have different schemas")
    names = sorted(provenance["2015"])
    history = parse_packet_rows(verified_csv(packet, manifest, "historical_training.csv"),
                                provenance["2015"], 2015, historical=True, spec=spec)
    later = parse_packet_rows(verified_csv(packet, manifest, "later_start_features.csv"),
                              provenance["2020"], 2020, historical=False, spec=spec)
    if history.keys() != later.keys() or any(
        any(history[cid][key] != later[cid][key] for key in ("x_m", "y_m", "spatial_block"))
        for cid in history
    ):
        raise ValueError("Cell geometry or group identity differs between observation periods")
    ids = sorted(history)
    points = np.array([[history[cid]["x_m"], history[cid]["y_m"]] for cid in ids])
    groups = np.array([history[cid]["spatial_block"] for cid in ids])
    size = config["block_size_m"]
    if any(group != f"{math.floor(x/size)}:{math.floor(y/size)}" for group, (x, y) in zip(groups, points)):
        raise ValueError("Feature packet block IDs differ from the configured projected grid")
    holdout = holdout_blocks(groups, config["seed"], config["holdout_every"])
    reserved = np.flatnonzero(np.isin(groups, sorted(holdout)))
    historical_eligible = np.array([i for i, cid in enumerate(ids) if history[cid]["start_eligible"]], dtype=int)
    available = np.array([i for i in historical_eligible if history[ids[i]]["observed_outcome"] != ""], dtype=int)
    non_holdout = available[~np.isin(groups[available], sorted(holdout))]
    selection = separated(points, non_holdout, reserved, config["validation_buffer_m"])
    labels = np.array([int(history[ids[i]]["observed_outcome"]) for i in selection], dtype=int)
    folds, reason = blocked_folds(points[selection], groups[selection], labels, config)
    fitted, tuning = ({}, {}) if reason else train_models(
        np.array([[history[ids[i]][field] for field in names] for i in selection], dtype=float),
        labels, folds, config["seed"])
    fitted_cells = set(ids[i] for i in selection) if fitted else set()
    fitted_groups = set(groups[selection]) if fitted else set()
    later_eligible = [cid for cid in ids if later[cid]["start_eligible"]]
    raw = np.array([[later[cid][field] for field in names] for cid in later_eligible], dtype=float)
    scores = {model: estimator.predict_proba(raw)[:, 1] for model, estimator in fitted.items()} if later_eligible else {}
    to_position = {cid: i for i, cid in enumerate(later_eligible)}
    freeze_id = fingerprint(path)[:16]
    rows = []
    for cid in ids:
        row = later[cid]
        i = to_position.get(cid)
        rows.append({
            **{key: manifest[key] for key in IDENTITY}, "cell_id": cid, "start_year": 2020, "end_year": 2025,
            "run_id": freeze_id, "spatial_block": row["spatial_block"],
            "start_eligible": row["start_eligible"], "start_exclusion_reason": row["start_exclusion_reason"],
            "held_out_geography": row["spatial_block"] in holdout, "cell_in_fit": cid in fitted_cells,
            "block_in_fit": row["spatial_block"] in fitted_groups,
            **{name: row[name] for name in spec.start_evidence},
            **{name: row[field] * sign if i is not None else None
               for name, (field, sign) in spec.baselines.items()},
            **{model: float(scores[model][i]) if i is not None and model in scores else None for model in MODELS},
        })
    fold_records = [{
        "fold": i, "training_cells": [ids[selection[x]] for x in tr],
        "validation_cells": [ids[selection[x]] for x in val],
        "training_blocks": sorted(set(groups[selection[tr]])),
        "validation_blocks": sorted(set(groups[selection[val]])),
        "training_negative_positive": counts[0], "validation_negative_positive": counts[1],
    } for i, (tr, val, counts) in enumerate(folds, 1)]
    with staged_output(output) as stage:
        write_csv(stage / spec.scores_file, rows, list(rows[0]))
        write_json(stage / "training_folds.json", {"held_out_blocks": sorted(holdout), "folds": fold_records,
                                                  "training_cells_used": sorted(fitted_cells)})
        if fitted:
            joblib.dump({"model_features": names, "models": fitted}, stage / "frozen_models.joblib")
        write_json(stage / spec.freeze_manifest, {
            **{key: manifest[key] for key in (*IDENTITY, "input_manifest_sha256", "review_sha256",
                                             "configuration_sha256")},
            "feature": spec.feature, "schema_version": 1, "run_id": freeze_id,
            "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
            "training_packet_manifest_sha256": fingerprint(path),
            "solver_status": "fitted" if fitted else reason, "trained_methods": list(fitted),
            "score_methods": [*spec.baselines, *fitted], "config": config, "feature_provenance": provenance,
            **{key: manifest[key] for key in spec.source_metadata}, "sklearn_version": sklearn_version,
            "implementation_sha256": fingerprint(Path(__file__)),
            "training_start_eligible": len(historical_eligible), "training_with_outcomes": len(available),
            "training_outcome_unavailable": len(historical_eligible)-len(available),
            "training_removed_holdout": len(available)-len(non_holdout),
            "training_removed_buffer": len(non_holdout)-len(selection), "training_cells_used": len(fitted_cells),
            "training_exclusion_counts": dict(sorted(Counter(
                history[cid]["start_exclusion_reason"] for cid in ids if not history[cid]["start_eligible"]
            ).items())),
            "training_negative_positive": np.bincount(labels, minlength=2).tolist(), "tuning": tuning,
            "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())},
        })


def evaluate_backtest(freeze, outcomes, output, spec, validate_outcome):
    paths = (freeze / spec.freeze_manifest, outcomes / "packet_manifest.json")
    if not all(path.is_file() for path in paths):
        status_file(output, spec, ["missing_frozen_rankings_or_2025_outcomes"])
        return
    scores = manifest_record(freeze, paths[0].name)
    target = manifest_record(outcomes, paths[1].name)
    if (scores["feature"] != spec.feature or target["feature"] != spec.feature or target["role"] != "final_outcomes"
            or target["target_year"] != 2025 or any(scores[key] != target[key] for key in (
                *IDENTITY, "input_manifest_sha256", "configuration_sha256", "review_sha256"))):
        raise ValueError("Final outcome packet differs from the frozen release or configuration")
    config = scores["config"]
    methods = scores["score_methods"]
    identity = {key: scores[key] for key in IDENTITY}
    observed = {}
    for row in verified_csv(outcomes, target, "outcomes_2025.csv"):
        cid = row["cell_id"]
        if (cid in observed or row["target_year"] != "2025" or row["observed_outcome"] not in ("", "0", "1")):
            raise ValueError(f"Invalid or duplicate 2025 outcome for {cid}")
        observed[cid] = {**row, **validate_outcome(row, config)}
    rows, seen = [], set()
    for row in verified_csv(freeze, scores, spec.scores_file):
        cid = row["cell_id"]
        if (cid in seen or cid not in observed or row["run_id"] != scores["run_id"] or
                any(row[key] != str(value) for key, value in identity.items()) or
                (row["start_year"], row["end_year"]) != ("2020", "2025") or
                any(row[key] not in ("True", "False") for key in
                    ("start_eligible", "held_out_geography", "cell_in_fit", "block_in_fit"))):
            raise ValueError(f"Invalid frozen score identity or date: {cid}")
        seen.add(cid)
        eligible = row["start_eligible"] == "True"
        future = observed[cid]
        value = future["observed_outcome"]
        evaluable = eligible and value != ""
        typed = {key: number(row[key]) for key in (*spec.baselines, *MODELS)}
        if eligible and any(typed[method] is None for method in methods):
            raise ValueError(f"Every scoring method must cover the same eligible cells: {cid}")
        rows.append({**row, **typed, "start_eligible": eligible,
                     **{key: number(row[key]) for key in spec.start_evidence},
                     "held_out_geography": row["held_out_geography"] == "True",
                     "cell_in_fit": row["cell_in_fit"] == "True", "block_in_fit": row["block_in_fit"] == "True",
                     **{key: future[key] for key in spec.evidence_fields},
                     **({"observed_sensitivity_outcome": int(future["observed_sensitivity_outcome"])
                         if evaluable else None} if spec.sensitivity else {}),
                     "outcome_evaluable": evaluable, "observed_outcome": int(value) if evaluable else None,
                     "outcome_unavailable_reason": ("start_ineligible" if not eligible
                                                    else future["outcome_unavailable_reason"] or None)})
    if seen != observed.keys():
        raise ValueError("Outcome and frozen cell footprints differ")
    rows.sort(key=lambda row: row["cell_id"])
    cohort = [row for row in rows if row["outcome_evaluable"]]
    strict = [row for row in cohort if row["held_out_geography"]]
    for row in rows:
        row["validation_scope"] = ("held_out_geography" if row["held_out_geography"] else "full_temporal")
        for method in (*spec.baselines, *MODELS):
            row[f"{method}_rank"] = None
            row[f"{method}_strict_rank"] = None
    for method in methods:
        for rank, row in enumerate(sorted(cohort, key=lambda r: (-r[method], r["cell_id"])), 1):
            row[f"{method}_rank"] = rank
        for rank, row in enumerate(sorted(strict, key=lambda r: (-r[method], r["cell_id"])), 1):
            row[f"{method}_strict_rank"] = rank
    evaluation, sensitivity = {}, {}
    for scope, subset in (("full_temporal", cohort), ("held_out_geography", strict)):
        evaluation[scope] = {}
        for method in methods:
            result = ranking_metrics(subset, method)
            result["block_bootstrap_ap"] = block_ap_interval(
                subset, method, config["minimum_test_spatial_blocks"], config["bootstrap_replicates"], config["seed"])
            evaluation[scope][method] = result
        if spec.sensitivity:
            strict_definition = [{**row, "observed_outcome": row["observed_sensitivity_outcome"]}
                                 for row in subset]
            sensitivity[scope] = {method: ranking_metrics(strict_definition, method) for method in methods}
    # Audit examples use the predeclared top-decile cut and stable ranks.
    examples = {}
    for model in methods:
        cutoff = math.ceil(len(cohort)/10)
        by_rank = sorted(cohort, key=lambda row: row[f"{model}_rank"])
        examples[model] = {
            name: next((row["cell_id"] for row in ordered if row["observed_outcome"] == truth
                       and (row[f"{model}_rank"] <= cutoff) == in_top), None)
            for name, truth, in_top, ordered in (("captured_emergence", 1, True, by_rank),
                                                 ("top_decile_false_positive", 0, True, by_rank),
                                                 ("lowest_ranked_missed_emergence", 1, False, reversed(by_rank)))
        }
    geometry = outcomes / "cells.geojson"
    if fingerprint(geometry) != target["files"]["cells.geojson"]:
        raise ValueError("Outcome geometry checksum mismatch")
    display = json.loads(geometry.read_text())
    keyed = {row["cell_id"]: row for row in rows}
    geometries = display["features"]
    if len(geometries) != len(rows) or {f["properties"]["cell_id"] for f in geometries} != seen or any(
        any(f["properties"][key] != value for key, value in identity.items()) for f in geometries
    ):
        raise ValueError("Display geometry identity differs from frozen scores")
    for feature in geometries:
        row = keyed[feature["properties"]["cell_id"]]
        feature["properties"].update({key: row[key] for key in (
            "run_id", "observed_outcome", "outcome_evaluable", "held_out_geography",
            *(f"{method}{suffix}" for method in methods for suffix in ("_rank", "_strict_rank")),
        )})
    status = "experimental" if scores["is_fixture"] else "not_evaluated"
    with staged_output(output) as stage:
        write_csv(stage / f"{spec.prefix}_backtest.csv", rows, list(rows[0]))
        write_json(stage / f"{spec.prefix}_backtest_map.geojson", display)
        plot_pr(stage / f"{spec.prefix}_precision_recall.png", evaluation["full_temporal"], scores["is_fixture"], spec.title)
        write_json(stage / spec.metrics_file, {
            **identity, "feature": spec.feature, "validation_status": status, "run_id": scores["run_id"],
            "model_status": scores["solver_status"], "configuration": config,
            "average_precision_definition": "Weighted mean of precision at successive recall increments",
            "ranking_method": "Relative susceptibility scores with ties by cell ID",
            "summary_by_cohort": evaluation, "examples": examples,
            **({"outcome_threshold_sensitivity": sensitivity} if spec.sensitivity else {}),
            **({"target_packet_counts": target["target_counts"]} if "target_counts" in target else {}),
            "counts": {"cells": len(rows), "start_eligible": sum(row["start_eligible"] for row in rows),
                       "outcome_evaluable": len(cohort), "strict_evaluable": len(strict),
                       "evaluable_cells_in_fit": sum(row["cell_in_fit"] for row in cohort),
                       "evaluable_cells_in_fit_blocks": sum(row["block_in_fit"] for row in cohort)},
            "start_exclusion_counts": dict(sorted(Counter(
                row["start_exclusion_reason"] for row in rows if not row["start_eligible"]).items())),
            "later_outcome_exclusion_counts": dict(sorted(Counter(
                row["outcome_unavailable_reason"] for row in rows if row["start_eligible"]
                and not row["outcome_evaluable"]).items())),
            "limitations": [
                *spec.limitations,
                "Full temporal evaluation can revisit training geography. The strict cohort reserves complete spatial blocks.",
                "One holdout interval limits temporal transfer conclusions. Scores are uncalibrated relative susceptibility.",
            ],
        })
        write_json(stage / f"{spec.prefix}_backtest_manifest.json", {
            **identity, "feature": spec.feature, "schema_version": 1, "validation_status": status,
            "input_manifest_sha256": scores["input_manifest_sha256"],
            "run_id": scores["run_id"], "freeze_manifest_sha256": fingerprint(paths[0]),
            "outcomes_manifest_sha256": fingerprint(paths[1]),
            "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())},
        })


def plot_pr(path, metrics, fixture, title):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(7, 5), layout="constrained")
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    for name, result in metrics.items():
        curve = result["precision_recall"]
        if curve:
            ax.step(curve["recall"], curve["precision"], where="post", label=name.replace("_", " "))
    baseline = next(iter(metrics.values()))["prevalence"]
    if baseline is not None:
        ax.axhline(baseline, color="grey", linestyle="--", label="Positive prevalence")
    if ax.lines:
        ax.legend()
    ax.set(xlabel="Recall", ylabel="Precision", xlim=(0, 1), ylim=(0, 1.03),
           title=("Synthetic fixture · " if fixture else "") + title)
    fig.savefig(path, dpi=150)
