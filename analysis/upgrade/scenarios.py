"""F11 bounded land-cover substitutions with held-out LST evaluation."""

import json
import math

import joblib
import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import shape
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from analysis.change.grid import fingerprint

from .exposure import number
from .features import CLASSES
from .growth_backtest import read_period_review
from .prediction import holdout_blocks
from .release import load_release, read_csv, staged_output, write_csv, write_json

FIELDS = ("built_frac", "veg_frac", "water_frac", "elevation_m")
LABEL = "Conditional modelled surface-temperature difference"


def composition(row):
    values = {kind: float(row[kind]) for kind in CLASSES}
    if any(not 0 <= v <= 1 for v in values.values()) or not math.isclose(sum(values.values()), 1, abs_tol=1e-9):
        raise ValueError("Land-cover fractions must be nonnegative and sum to one")
    return values


def substitute(baseline, source, destination, amount, eligible_fraction):
    values = composition(baseline)
    if source not in CLASSES or destination not in CLASSES or source == destination or not 0 <= amount <= 1:
        raise ValueError("Invalid land-cover substitution")
    if not 0 <= eligible_fraction <= 1 or amount > min(values[source], eligible_fraction):
        raise ValueError("Substitution exceeds source cover or evidenced eligible area")
    values[source] -= amount
    values[destination] += amount
    return composition(values)


def vector(cover, elevation):
    return [cover["built"], cover["veg"], cover["water"], elevation]


def metrics(y, forecast, points):
    if not len(y):
        return {"n": 0, "mae_c": None, "rmse_c": None, "bias_c": None, "residual_moran_i": None}
    residual = forecast - y
    centered = residual - np.mean(residual)
    pairs = cKDTree(points).query_pairs(450, output_type="ndarray") if len(y) >= 3 else np.empty((0, 2), dtype=int)
    denominator = float(np.sum(centered**2))
    moran = (float(len(y) / len(pairs) * np.sum(centered[pairs[:, 0]] * centered[pairs[:, 1]]) / denominator)
             if len(pairs) and denominator > 1e-12 else None)
    return {"n": len(y), "mae_c": float(np.mean(abs(residual))), "rmse_c": float(np.sqrt(np.mean(residual**2))),
            "bias_c": float(np.mean(residual)), "residual_moran_i": moran, "neighbor_pairs": len(pairs)}


def fit_models(train, config):
    x, y = np.array([r["x"] for r in train]), np.array([r["lst_c"] for r in train])
    if len(x) < config["minimum_fit_cells"] or np.linalg.matrix_rank(np.column_stack([x, np.ones(len(x))])) < len(FIELDS)+1:
        return None
    models = {"linear": make_pipeline(StandardScaler(), LinearRegression()),
              "ridge": make_pipeline(StandardScaler(), Ridge(alpha=config["ridge_alpha"]))}
    return {name: model.fit(x, y) for name, model in models.items()}, x, float(np.mean(y))


def model_support(model, training, rows, max_distance):
    rows = np.asarray(rows)
    within = np.all((rows >= training.min(axis=0) - 1e-9) & (rows <= training.max(axis=0) + 1e-9), axis=1)
    scaler = model.named_steps["standardscaler"]
    nearest, _ = cKDTree(scaler.transform(training)).query(scaler.transform(rows))
    return bool(np.all(within & (nearest <= max_distance))), nearest.tolist()


def evaluate(models, rows, baseline):
    if not rows:
        return {"spatial_blocks": 0, "models": {name: metrics([], [], []) for name in ("mean_baseline", *models)}}
    x = np.asarray([r["x"] for r in rows])
    y, points = np.asarray([r["lst_c"] for r in rows]), np.asarray([r["xy"] for r in rows])
    predictions = {name: model.predict(x) for name, model in models.items()}
    predictions["mean_baseline"] = np.full(len(y), baseline)
    return {"spatial_blocks": len({r["block"] for r in rows}),
            "models": {name: metrics(y, p, points) for name, p in predictions.items()}}


def run_scenarios(release, config_path, auxiliary, output, review=None, thermal_review=None):
    cfg = json.loads(config_path.read_text())
    period = tuple(cfg["period"])
    if (len(period) != 2 or period[0] >= period[1] or not 0 < cfg["minimum_support"] <= 1
            or cfg["block_size_m"] <= 0 or cfg["holdout_every"] < 2 or not cfg["scenarios"]
            or cfg["minimum_fit_cells"] < 5 or cfg["minimum_validation_cells"] < 1
            or cfg["minimum_validation_blocks"] < 2 or not 0 <= cfg["min_baseline_mae_improvement"] < 1
            or not math.isfinite(cfg["max_standardized_neighbor_distance"]) or cfg["max_standardized_neighbor_distance"] <= 0
            or cfg["ridge_alpha"] <= 0):
        raise ValueError("Invalid scenario configuration")
    for spec in cfg["scenarios"].values():
        if spec["from"] != "agri_barren" or spec["to"] != "veg" or not 0 <= spec["fraction"] <= 1:
            raise ValueError("This release supports agri/barren-to-vegetation substitutions")
    path = release / "release_manifest.json"

    def block(reasons, evaluations=None):
        with staged_output(output) as stage:
            write_json(stage / "cooling_model_metrics.json", {"feature": "F11", "validation_status": "blocked",
                       "unavailable_reasons": reasons, "evaluation": evaluations})

    if not path.is_file():
        block(["missing_joint_annual_release", "classification_validation"])
        return
    manifest, geometries, annual, _ = load_release(release)
    identity = {k: manifest[k] for k in ("grid_id", "release_id", "is_fixture")}
    sha = fingerprint(path)
    ids = {f["properties"]["cell_id"] for f in geometries}
    gate, _ = read_period_review(review, manifest, sha, ids, (period,))
    if gate is None:
        block(["classification_validation"])
        return
    if not manifest["is_fixture"]:
        if thermal_review is None or not thermal_review.is_file():
            block(["thermal_period_review"])
            return
        approval = json.loads(thermal_review.read_text())
        if not (approval.get("input_manifest_sha256") == sha and approval.get("period") == list(period)
                and approval.get("validation_status") == "validated" and approval.get("reviewer") and approval.get("evidence")):
            raise ValueError("Comparable seasonal thermal review must match the release and period")
    if not auxiliary.is_file():
        block(["missing_elevation_and_eligible_land_inventory"])
        return
    aux = json.loads(auxiliary.read_text())
    datafile = auxiliary.parent / aux["path"]
    if (any(aux.get(k) != v for k, v in identity.items()) or aux.get("input_manifest_sha256") != sha
            or not aux.get("source_id") or not aux.get("version") or fingerprint(datafile) != aux["sha256"]):
        raise ValueError("Ancillary inputs must bind this release and declare source provenance")
    if not manifest["is_fixture"] and (aux.get("validation_status") != "validated" or not aux.get("reviewer")
                                        or not aux.get("evidence") or aux.get("eligible_land_year") != period[1]):
        block(["ancillary_suitability_review"])
        return
    ancillary = {}
    for row in read_csv(datafile):
        cid = row["cell_id"]
        if cid in ancillary or cid not in ids or any(row[k] != str(v) for k, v in identity.items()):
            raise ValueError("Mixed or duplicate ancillary cell")
        elevation, available = number(row["elevation_m"]), number(row["eligible_agri_barren_frac"])
        if available is not None and not 0 <= available <= 1:
            raise ValueError("Eligible land fraction outside [0,1]")
        ancillary[cid] = (elevation, available)
    project = Transformer.from_crs(4326, manifest["crs"], always_xy=True)
    coords = {}
    for feature in geometries:
        point = shape(feature["geometry"]).representative_point()
        coords[feature["properties"]["cell_id"]] = project.transform(point.x, point.y)
    cell_blocks = {cid: tuple(math.floor(v/cfg["block_size_m"]) for v in xy) for cid, xy in coords.items()}
    holdout = holdout_blocks(cell_blocks.values(), cfg["seed"], cfg["holdout_every"])
    observations = []
    for row in annual:
        cid, year = row["cell_id"], int(row["year"])
        elevation, _ = ancillary.get(cid, (None, None))
        if (year not in period or cid in gate[period] or elevation is None
                or (number(row.get("lulc_lst_valid_frac")) or 0) < cfg["minimum_support"]):
            continue
        cover = composition({kind: row[f"lulc_lst_{kind}_frac"] for kind in CLASSES})
        observations.append({"cell_id": cid, "year": year, "cover": cover, "xy": coords[cid],
                             "block": cell_blocks[cid], "x": vector(cover, elevation),
                             "lst_c": number(row["lulc_lst_mean_c"])})
    train = [r for r in observations if r["year"] == period[0] and r["block"] not in holdout]
    spatial = [r for r in observations if r["year"] == period[0] and r["block"] in holdout]
    temporal = [r for r in observations if r["year"] == period[1]]
    strict = [r for r in temporal if r["block"] in holdout]
    result = fit_models(train, cfg)
    if result is None:
        block(["insufficient_joint_support_or_compositional_rank"])
        return
    models, training, mean = result
    validation = {name: evaluate(models, rows, mean) for name, rows in
                  (("spatial", spatial), ("later_year_all", temporal), ("later_year_heldout_geography", strict))}
    for cohort in ("spatial", "later_year_heldout_geography"):
        test = validation[cohort]
        linear, baseline = test["models"]["linear"], test["models"]["mean_baseline"]
        if (test["spatial_blocks"] < cfg["minimum_validation_blocks"] or linear["n"] < cfg["minimum_validation_cells"]
                or baseline["mae_c"] <= 0 or linear["mae_c"] > baseline["mae_c"]*(1-cfg["min_baseline_mae_improvement"])):
            block(["heldout_support_or_model_skill"], validation)
            return
    scenarios = []
    by_cell = {r["cell_id"]: r for r in temporal}
    for cid in sorted(ids):
        base = by_cell.get(cid)
        elevation, feasible = ancillary.get(cid, (None, None))
        for name, spec in sorted(cfg["scenarios"].items()):
            record = {**identity, "cell_id": cid, "year": period[1], "scenario_id": name,
                      "model_version": "composition-linear-v1", "units": "degC", "reported_quantity": LABEL,
                      "substitution_fraction": spec["fraction"], "eligible_land_frac": feasible, "elevation_m": elevation,
                      "feasibility_status": "field_verification_required", "support_status": "missing_joint_or_ancillary_support",
                      "baseline_prediction_c": None, "scenario_prediction_c": None, "delta_model_c": None, "ridge_delta_c": None,
                      "baseline_neighbor_distance": None, "scenario_neighbor_distance": None}
            record.update({f"{label}_{kind}_frac": None for label in ("baseline", "scenario") for kind in CLASSES})
            if base:
                record.update({f"baseline_{kind}_frac": value for kind, value in base["cover"].items()})
            if base and feasible is not None:
                try:
                    composition_after = substitute(base["cover"], spec["from"], spec["to"], spec["fraction"], feasible)
                except ValueError:
                    record["support_status"] = "insufficient_substitutable_area"
                else:
                    pair = [base["x"], vector(composition_after, elevation)]
                    supported, distances = model_support(models["linear"], training, pair, cfg["max_standardized_neighbor_distance"])
                    record.update(baseline_neighbor_distance=distances[0], scenario_neighbor_distance=distances[1],
                                  support_status="supported" if supported else "extrapolation")
                    record.update({f"scenario_{kind}_frac": value for kind, value in composition_after.items()})
                    if supported:
                        before, after = models["linear"].predict(pair)
                        alternative = models["ridge"].predict(pair)
                        record.update(baseline_prediction_c=float(before), scenario_prediction_c=float(after),
                                      delta_model_c=float(after-before), ridge_delta_c=float(alternative[1]-alternative[0]))
            scenarios.append(record)
    status = "experimental" if manifest["is_fixture"] else "not_evaluated"
    with staged_output(output) as stage:
        write_csv(stage / "cooling_scenarios.csv", scenarios, list(scenarios[0]))
        joblib.dump(models, stage / "composition_models.joblib")
        write_json(stage / "cooling_model_metrics.json", {**identity, "feature": "F11", "validation_status": status,
                   "evaluation": validation, "configuration": cfg, "fit_cells": len(train), "heldout_blocks": sorted(holdout),
                   "supported_scenarios": sum(row["support_status"] == "supported" for row in scenarios),
                   "limitations": ["Trained on one baseline season and evaluated on the later season.",
                                   "Adjusted for elevation; agriculture/barren is the omitted composition.",
                                   "Ridge is a specification sensitivity; causal uncertainty is undetermined."]})
        write_json(stage / "cooling_scenario_manifest.json", {**identity, "feature": "F11", "validation_status": status,
                   "input_manifest_sha256": sha, "auxiliary_manifest_sha256": fingerprint(auxiliary),
                   "configuration_sha256": fingerprint(config_path),
                   "classification_review_sha256": fingerprint(review) if not manifest["is_fixture"] else None,
                   "thermal_review_sha256": fingerprint(thermal_review) if not manifest["is_fixture"] else None,
                   "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())}})
