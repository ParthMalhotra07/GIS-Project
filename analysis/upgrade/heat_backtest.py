"""F09 prepare historical packets, freeze rankings, and evaluate 2025 separately."""

import json
import math

import numpy as np
from pyproj import CRS, Transformer
from scipy.spatial import cKDTree
from shapely.geometry import shape

from analysis.change.grid import fingerprint

from .exposure import number
from .backtest import IDENTITY, STARTS, BacktestSpec, evaluate_backtest, freeze_backtest, status_file, write_packets
from .prediction import validate_cutoff
from .release import load_release

YEARS = (2005, 2010, 2015, 2020, 2025)
SPEC = BacktestSpec(
    feature="F09", prefix="heat", title="2020–2025 mapped hotspot emergence",
    baselines={"starting_lst": ("start_lst_c", 1), "starting_gi_z": ("start_hotspot_z", 1)},
    evidence_fields=("target_thermal_coverage",),
    source_metadata=("hotspot_method", "hotspot_run_id", "hotspot_run_sha256"),
    limitations=(
        "Mapped hotspot status is relative to the annual thermal distribution and common Gi* policy.",
        "Annual Gi* labels and Z scores already use the full adopted study footprint.",
    ),
)


def validate_config(config):
    integers = ("seed", "block_size_m", "neighbour_radius_m", "validation_buffer_m", "holdout_every",
                "cv_folds", "minimum_class_per_fold", "minimum_test_spatial_blocks", "bootstrap_replicates")
    if (not config["version"] or any(type(config[key]) is not int or config[key] < 0 for key in integers)
            or min(config["block_size_m"], config["neighbour_radius_m"], config["minimum_class_per_fold"]) <= 0
            or config["validation_buffer_m"] < 2 * config["neighbour_radius_m"]
            or config["cv_folds"] < 2 or config["holdout_every"] < 2 or config["minimum_test_spatial_blocks"] < 3
            or any(not 0 < config[key] <= 1 for key in ("minimum_thermal_coverage", "minimum_index_coverage"))):
        raise ValueError("Invalid heat backtest configuration")


def features_at(baseline, indices):
    years = {
        "start_lst_c": [baseline], "lst_change_from_prior_c": [baseline-5, baseline],
        "start_hotspot_z": [baseline], "prior_hotspot_fraction": [baseline-10, baseline-5],
        "neighbor_lst_c": [baseline], "neighbor_hotspot_fraction": [baseline],
        "start_thermal_coverage": [baseline],
        **{f"start_{band}": [baseline] for band in indices},
    }
    validate_cutoff(years, baseline)
    return years


def tested(row):
    if row["hotspot_status"] == "tested" and row["hotspot_flag"] in ("True", "False"):
        return row["hotspot_flag"] == "True"
    return None


def coverage(row):
    result = number(row["thermal_valid_frac"])
    if result is not None and not 0 <= result <= 1:
        raise ValueError("Thermal coverage must be a fraction")
    return result or 0


def target(row, config):
    flag = tested(row)
    if coverage(row) < config["minimum_thermal_coverage"]:
        return None, "insufficient_target_thermal_coverage"
    return (int(flag), None) if flag is not None else (None, "target_hotspot_unavailable")


def make_features(annual, ids, geometry, manifest, config, indices, baseline):
    crs = CRS.from_user_input(manifest["crs"])
    if not crs.is_projected or any(axis.unit_name != "metre" for axis in crs.axis_info):
        raise ValueError("Projected metre coordinates are required for backtesting")
    transform = Transformer.from_crs(4326, crs, always_xy=True)
    points = []
    for cid in ids:
        center = shape(geometry[cid]).representative_point()
        points.append(transform.transform(center.x, center.y))
    xy = np.array(points)
    neighbors = cKDTree(xy).query_ball_point(xy, config["neighbour_radius_m"], return_sorted=True)
    starts = [annual[cid, baseline] for cid in ids]
    usable = [coverage(row) >= config["minimum_thermal_coverage"] for row in starts]
    neighbors_lst = [number(row["lst_mean_c"]) if ok else None for row, ok in zip(starts, usable)]
    neighbors_hot = [tested(row) if ok else None for row, ok in zip(starts, usable)]

    def average(data, adjacent):
        values = [data[j] for j in adjacent if data[j] is not None]
        return sum(values) / len(values) if values else None

    result = []
    for i, cid in enumerate(ids):
        row = starts[i]
        heat, z = number(row["lst_mean_c"]), number(row["hotspot_z"])
        hot = tested(row)
        old = annual[cid, baseline - 5]
        past = [annual[cid, year] for year in (baseline-10, baseline-5)]
        prev = number(old["lst_mean_c"]) if coverage(old) >= config["minimum_thermal_coverage"] else None
        flags = [tested(p) if coverage(p) >= config["minimum_thermal_coverage"] else None for p in past]
        nearby = [j for j in neighbors[i] if i != j]
        reasons = ("insufficient_start_thermal_coverage" if not usable[i] or heat is None else
                   "start_hotspot_unavailable" if hot is None or z is None else "already_hotspot" if hot else None)
        values = {
            "start_lst_c": heat, "start_hotspot_z": z, "start_thermal_coverage": coverage(row),
            "lst_change_from_prior_c": heat - prev if heat is not None and prev is not None else None,
            "prior_hotspot_fraction": sum(flags)/2 if all(flag is not None for flag in flags) else None,
            "neighbor_lst_c": average(neighbors_lst, nearby), "neighbor_hotspot_fraction": average(neighbors_hot, nearby),
        }
        for band in indices:
            support = number(row[f"{band}_valid_frac"]) or 0
            minimum, maximum = number(row[f"{band}_min"]), number(row[f"{band}_max"])
            value = number(row[f"{band}_mean"])
            values[f"start_{band}"] = (value if support >= config["minimum_index_coverage"]
                                      and minimum is not None and maximum is not None
                                      and -1 <= minimum <= maximum <= 1 else None)
        x, y = points[i]
        size = config["block_size_m"]
        result.append({"cell_id": cid, "start_year": baseline, "end_year": baseline+5,
                       "spatial_block": f"{math.floor(x/size)}:{math.floor(y/size)}", "x_m": x, "y_m": y,
                       "start_eligible": reasons is None, "start_exclusion_reason": reasons, **values})
    return result


def prepare_heat(release, config_path, output, review=None):
    config = json.loads(config_path.read_text())
    validate_config(config)
    release_manifest = release / "release_manifest.json"
    if not release_manifest.is_file():
        status_file(output, SPEC, ["missing_thermal_hotspot_release"])
        return
    manifest, features, annual, _ = load_release(release)
    if not set(YEARS).issubset(manifest["years"]) or manifest["hotspot_source"] is None:
        status_file(output, SPEC, ["missing_comparable_five_epoch_thermal_hotspot_inputs"])
        return
    release_sha = fingerprint(release_manifest)
    identity = {key: manifest[key] for key in IDENTITY}
    review_sha, indices = None, []
    if not manifest["is_fixture"]:
        if review is None or not review.is_file():
            status_file(output, SPEC, ["missing_five_epoch_hotspot_and_thermal_qa"])
            return
        evidence = json.loads(review.read_text())
        if (evidence.get("validation_status") != "validated" or evidence.get("years") != list(YEARS)
                or evidence.get("input_manifest_sha256") != release_sha
                or not evidence.get("reviewer") or not evidence.get("thermal_evidence")
                or not evidence.get("comparable_hotspot_evidence")):
            raise ValueError("Review must attest five-epoch thermal and comparable hotspot evidence")
        indices = sorted(set(evidence.get("validated_index_bands", [])))
        if set(indices) - {"ndvi", "ndbi"} or (indices and not evidence.get("spectral_evidence")):
            raise ValueError("Index covariates require an explicit spectral review")
        review_sha = fingerprint(review)
    annual = {(row["cell_id"], int(row["year"])): row for row in annual}
    geography = {f["properties"]["cell_id"]: f["geometry"] for f in features}
    ids = sorted(geography)
    history, start = [make_features(annual, ids, geography, manifest, config, indices, b) for b in STARTS]
    for row in history:
        observed, reason = target(annual[row["cell_id"], 2020], config)
        row.update(observed_outcome=observed, outcome_unavailable_reason=reason)
    futures = []
    for cid in ids:
        source = annual[cid, 2025]
        observed, reason = target(source, config)
        futures.append({"cell_id": cid, "target_year": 2025,
                        "observed_outcome": observed, "outcome_unavailable_reason": reason,
                        "target_thermal_coverage": coverage(source)})
    common = {**identity, "feature": "F09", "schema_version": 1, "input_manifest_sha256": release_sha,
              "review_sha256": review_sha, "configuration_sha256": fingerprint(config_path)}
    training_details = {
        "config": config, "feature_provenance": {str(year): features_at(year, indices) for year in STARTS},
        "hotspot_method": manifest["hotspot_source"]["method"], "hotspot_run_id": manifest["hotspot_source"]["run_id"],
        "hotspot_run_sha256": manifest["hotspot_source"]["run_sha256"],
    }
    write_packets(output, common, history, start, futures, features, training_details)


def validate_provenance(baseline, provenance):
    indices = [band for band in ("ndvi", "ndbi") if f"start_{band}" in provenance]
    if provenance != features_at(baseline, indices):
        raise ValueError("Feature timestamps and definitions do not match the baseline")


def validate_outcome(row, config):
    value = number(row["target_thermal_coverage"])
    if value is None or not 0 <= value <= 1 or (row["observed_outcome"] != "" and
                                               value < config["minimum_thermal_coverage"]):
        raise ValueError(f"2025 label conflicts with stated thermal coverage for {row['cell_id']}")
    return {"target_thermal_coverage": value}


def freeze_heat(packet, output):
    freeze_backtest(packet, output, SPEC, validate_config, validate_provenance)


def evaluate_heat(freeze, outcomes, output):
    evaluate_backtest(freeze, outcomes, output, SPEC, validate_outcome)
