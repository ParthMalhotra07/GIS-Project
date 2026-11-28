"""F10 mapped urban expansion with baseline-only features and reviewed outcomes."""

from collections import Counter
import json
import math
from pathlib import Path

from affine import Affine
import numpy as np
from pyproj import Transformer
import rasterio
from scipy.spatial import cKDTree
from shapely.geometry import shape
import shapely

from analysis.change.grid import Grid, eligible_pixels, fingerprint, load_contract

from .backtest import (IDENTITY, STARTS, BacktestSpec, evaluate_backtest,
                       freeze_backtest, status_file, write_packets)
from .exposure import number
from .features import CLASSES, read_band
from .release import load_release

PAIRS = ((2015, 2020), (2020, 2025))
EVIDENCE = ("target_joint_lulc_coverage", "target_joint_valid_pixels", "target_joint_valid_area_m2",
            "target_joint_start_nonbuilt_frac", "observed_gross_new_built_frac",
            "observed_net_built_change_frac", "transition_qa_status")
FEATURES = ("start_lulc_coverage", *(f"start_{kind}_frac" for kind in CLASSES),
            "neighbor_built_frac", "distance_to_existing_built_m", "built_within_search_radius")
SPEC = BacktestSpec(
    feature="F10", prefix="growth", title="2020–2025 mapped built-up expansion",
    baselines={"existing_built_proximity": ("distance_to_existing_built_m", -1)},
    start_evidence=("start_lulc_coverage", "start_built_frac", "distance_to_existing_built_m",
                    "built_within_search_radius"),
    evidence_fields=EVIDENCE, historical_evidence=EVIDENCE,
    source_metadata=("classification_gates", "distance_input_sha256_by_year", "historical_counts"),
    limitations=(
        "Outcomes represent mapped gross new built-up cover, subject to independent classification review.",
        "Distances use native built pixel centres inside the available AOI, with a fixed search cap.",
        "The scope does not include a 2030 projection.",
    ),
    sensitivity=True,
)


def validate_config(config):
    integers = ("seed", "block_size_m", "neighbour_radius_m", "distance_cap_m", "validation_buffer_m",
                "holdout_every", "cv_folds", "minimum_class_per_fold", "minimum_test_spatial_blocks",
                "bootstrap_replicates")
    fractions = ("minimum_start_lulc_coverage", "minimum_joint_lulc_coverage", "minimum_start_nonbuilt_frac",
                 "minimum_joint_start_nonbuilt_frac", "positive_new_built_frac", "sensitivity_new_built_frac")
    if (not config["version"] or any(type(config[key]) is not int or config[key] < 0 for key in integers)
            or min(config["block_size_m"], config["neighbour_radius_m"], config["distance_cap_m"],
                   config["minimum_class_per_fold"]) <= 0 or config["cv_folds"] < 2
            or config["holdout_every"] < 2 or config["minimum_test_spatial_blocks"] < 3
            or config["validation_buffer_m"] < 2 * max(config["neighbour_radius_m"], config["distance_cap_m"])
            or any(not 0 < config[key] <= 1 for key in fractions)
            or config["sensitivity_new_built_frac"] <= config["positive_new_built_frac"]):
        raise ValueError("Invalid growth backtest configuration")


def validate_provenance(baseline, provenance):
    if provenance != {name: [baseline] for name in FEATURES}:
        raise ValueError("Growth features must come from the stated baseline epoch")


def read_period_review(review, manifest, release_sha, cell_ids, pairs=PAIRS):
    """Read a reviewed F01 decision for both required conversion periods."""
    if manifest["is_fixture"]:
        return {pair: set() for pair in pairs}, [{"period_start": start, "period_end": end,
                                                 "status": "synthetic_fixture"} for start, end in pairs]
    if review is None or not review.is_file():
        return None, None
    data = json.loads(review.read_text())
    identity = {key: manifest[key] for key in IDENTITY}
    if data.get("feature") != "F01" or data.get("input_manifest_sha256") != release_sha or any(
        data.get(key) != value for key, value in identity.items()
    ):
        raise ValueError("Independent F01 review must describe the exact growth input release")
    if data.get("validation_status") != "validated":
        return None, None
    gates = {}
    for gate in data["period_gates"]:
        pair = gate["period_start"], gate["period_end"]
        if pair in gates:
            raise ValueError(f"Duplicate F01 period decision: {pair}")
        gates[pair] = gate
    exclusions = {}
    for pair in pairs:
        gate = gates.get(pair, {})
        if (gate.get("status") != "validated" or not gate.get("reviewer") or not gate.get("evidence")
                or not gate.get("preapproved_criteria")
                or any(type(gate.get(key)) is not int or gate[key] <= 0
                       for key in ("independent_class_support", "independent_transition_support"))):
            return None, None
        ids = gate["excluded_cell_ids"]
        if len(ids) != len(set(ids)) or not set(ids) <= cell_ids:
            raise ValueError(f"Invalid excluded cell IDs in F01 period {pair}")
        exclusions[pair] = set(ids)
    summary = [{"period_start": start, "period_end": end, "status": "validated"}
               for start, end in pairs]
    return exclusions, summary


def fraction(value):
    result = number(value)
    if result is not None and not 0 <= result <= 1:
        raise ValueError("Expected land-cover fraction in [0,1]")
    return result


def target(row, config, qa_excluded=False):
    coverage = fraction(row["joint_valid_frac"])
    built = fraction(row["start_built_frac"])
    gross = fraction(row["new_built_frac"])
    net = number(row["delta_built_frac"])
    available_nonbuilt = 1 - built if built is not None else None
    if gross is not None and (built is None or net is None or gross > available_nonbuilt + 1e-9
                              or not -1e-9 <= gross-net <= built + 1e-9):
        raise ValueError("Gross and net built-up change are inconsistent with joint starting fractions")
    reason = None
    if qa_excluded:
        reason = "classification_qa_excluded"
    elif coverage is None or gross is None:
        reason = row["unavailable_reason"] or "missing_joint_lulc_support"
    elif coverage < config["minimum_joint_lulc_coverage"]:
        reason = "insufficient_joint_lulc_coverage"
    elif available_nonbuilt < config["minimum_joint_start_nonbuilt_frac"]:
        reason = "insufficient_joint_start_nonbuilt"
    return {
        "observed_outcome": int(gross >= config["positive_new_built_frac"]) if reason is None else None,
        "observed_sensitivity_outcome": int(gross >= config["sensitivity_new_built_frac"]) if reason is None else None,
        "outcome_unavailable_reason": reason, "target_joint_lulc_coverage": coverage,
        "target_joint_valid_pixels": row["joint_valid_pixels"], "target_joint_valid_area_m2": row["joint_valid_area_m2"],
        "target_joint_start_nonbuilt_frac": available_nonbuilt, "observed_gross_new_built_frac": gross,
        "observed_net_built_change_frac": net, "transition_qa_status": "excluded" if qa_excluded else "accepted_period",
    }


def validate_outcome(row, config):
    evidence = {key: number(row[key]) for key in EVIDENCE[:-1]}
    evidence["transition_qa_status"] = row["transition_qa_status"]
    pixels = evidence["target_joint_valid_pixels"]
    if pixels is not None and (pixels < 0 or not pixels.is_integer()):
        raise ValueError("Expected a nonnegative integer joint pixel count")
    evidence["target_joint_valid_pixels"] = int(pixels) if pixels is not None else None
    if evidence["transition_qa_status"] not in ("accepted_period", "excluded"):
        raise ValueError("Unknown classification QA outcome status")
    if row["observed_outcome"] != "":
        gross = fraction(row["observed_gross_new_built_frac"])
        required = (
            (fraction(row["target_joint_lulc_coverage"]), config["minimum_joint_lulc_coverage"]),
            (fraction(row["target_joint_start_nonbuilt_frac"]), config["minimum_joint_start_nonbuilt_frac"]),
        )
        if (evidence["transition_qa_status"] != "accepted_period" or gross is None or not pixels
                or not evidence["target_joint_valid_area_m2"] or evidence["target_joint_valid_area_m2"] <= 0
                or any(value is None or value < minimum for value, minimum in required)
                or row["observed_outcome"] != str(int(gross >= config["positive_new_built_frac"]))
                or row["observed_sensitivity_outcome"] != str(int(gross >= config["sensitivity_new_built_frac"]))):
            raise ValueError("Outcome conflicts with frozen growth thresholds, joint support or F01 gate")
    elif row["observed_sensitivity_outcome"] != "":
        raise ValueError("Sensitivity outcome requires the same evaluable support")
    return evidence


def source_distances(points, manifest, features, baseline, cap):
    source = manifest["sources"].get(str(baseline), {}).get("class_id")
    if source is None:
        raise ValueError(f"Missing named class raster for {baseline}")
    path = Path(source["path"])
    if fingerprint(path) != source["sha256"] or source["grid_id"] != manifest["source_grid_id"]:
        raise ValueError(f"Starting LULC raster identity changed for {baseline}")
    if manifest["is_fixture"]:
        aoi = shapely.union_all([shape(f["geometry"]) for f in features])
        with rasterio.open(path) as raster:
            grid = Grid(manifest["source_grid_id"], "fixture", manifest["crs"],
                        Affine(*manifest["affine"]), raster.width, raster.height)
    else:
        grid, aoi, _ = load_contract()
        if grid.grid_id != manifest["grid_id"] or list(grid.affine)[:6] != manifest["affine"]:
            raise ValueError("Starting raster grid differs from the canonical G00 release")
    values, valid = read_band(path, grid, "class_id")
    search = eligible_pixels(grid, aoi)
    domain = manifest["domain"]
    if domain:
        r, c = domain["row"], domain["col"]
        in_window = np.zeros_like(search)
        in_window[r:r+domain["height"], c:c+domain["width"]] = True
        search &= in_window
    rows, cols = np.nonzero(search & valid & (values == 1))
    if len(rows):
        x, y = grid.affine @ (cols + .5, rows + .5)
        distances, _ = cKDTree(np.column_stack([x, y])).query(points, distance_upper_bound=cap + 1e-9)
    else:
        distances = np.full(len(points), np.inf)
    found = np.isfinite(distances)
    return np.minimum(distances, cap), found, source["sha256"]


def make_features(annual, manifest, features, config, baseline):
    project = Transformer.from_crs(4326, manifest["crs"], always_xy=True).transform
    keys = [f["properties"]["cell_id"] for f in features]
    centers = []
    for feature in features:
        geom = shapely.transform(shape(feature["geometry"]), project, interleaved=False)
        centroid = geom.centroid
        center = centroid if geom.covers(centroid) else geom.representative_point()
        centers.append((center.x, center.y))
    points = np.array(centers)
    distances, found, digest = source_distances(points, manifest, features, baseline, config["distance_cap_m"])
    neighbors = cKDTree(points).query_ball_point(points, config["neighbour_radius_m"], return_sorted=True)
    records = [annual[cid, baseline] for cid in keys]
    coverages = [fraction(r["lulc_valid_frac"]) for r in records]
    built = [fraction(r["built_frac"]) for r in records]
    rows = []
    for i, cell in enumerate(keys):
        adjacent = [j for j in neighbors[i] if j != i and built[j] is not None
                    and (coverages[j] or 0) >= config["minimum_start_lulc_coverage"]]
        weights = [number(records[j]["lulc_valid_area_m2"]) for j in adjacent]
        nearby = float(np.average([built[j] for j in adjacent], weights=weights)) if weights else None
        reason = ("insufficient_start_lulc_coverage" if (coverages[i] or 0) < config["minimum_start_lulc_coverage"]
                  else "missing_start_composition" if built[i] is None
                  else "insufficient_start_nonbuilt" if 1-built[i] < config["minimum_start_nonbuilt_frac"]
                  else None)
        x, y = points[i]
        size = config["block_size_m"]
        rows.append({"cell_id": cell, "start_year": baseline, "end_year": baseline+5,
                     "spatial_block": f"{math.floor(x/size)}:{math.floor(y/size)}", "x_m": x, "y_m": y,
                     "start_eligible": reason is None, "start_exclusion_reason": reason,
                     "start_lulc_coverage": coverages[i],
                     **{f"start_{kind}_frac": fraction(records[i][f"{kind}_frac"]) for kind in CLASSES},
                     "neighbor_built_frac": nearby, "distance_to_existing_built_m": float(distances[i]),
                     "built_within_search_radius": int(found[i])})
    return rows, digest


def outcome_counts(rows):
    return {
        "start_ineligible": sum(not row["start_eligible"] for row in rows),
        "positive": sum(row["start_eligible"] and row["observed_outcome"] == 1 for row in rows),
        "negative": sum(row["start_eligible"] and row["observed_outcome"] == 0 for row in rows),
        "start_eligible_outcome_unavailable": dict(sorted(Counter(
            row["outcome_unavailable_reason"] for row in rows
            if row["start_eligible"] and row["observed_outcome"] is None
        ).items())),
    }


def prepare_growth(release, config_path, output, review=None):
    config = json.loads(config_path.read_text())
    validate_config(config)
    path = release / "release_manifest.json"
    if not path.is_file():
        status_file(output, SPEC, ["missing_classification_release", "classification_validation"])
        return
    manifest, features, annual, periods = load_release(release)
    digest = fingerprint(path)
    identity = {key: manifest[key] for key in IDENTITY}
    ids = {feature["properties"]["cell_id"] for feature in features}
    exclusions, gates = read_period_review(review, manifest, digest, ids)
    if exclusions is None:
        status_file(output, SPEC, ["classification_validation"])
        return
    if any("class_id" not in manifest["sources"].get(str(year), {}) for year in (2015, 2020, 2025)):
        status_file(output, SPEC, ["missing_required_classification_epochs"])
        return
    if not manifest["is_fixture"] and manifest["scope"] != "final":
        status_file(output, SPEC, ["classification_release_has_no_full_study_footprint"])
        return
    source_paths = [Path(manifest["sources"][str(year)]["class_id"]["path"]) for year in STARTS]
    if any(not source.is_file() for source in source_paths):
        status_file(output, SPEC, ["missing_starting_classification_rasters"])
        return
    source_annual = {(r["cell_id"], int(r["year"])): r for r in annual}
    source_periods = {(r["cell_id"], r["period_start"], r["period_end"]): r for r in periods
                      if r["support_id"] == "lulc_pair"}
    if any((cid, start, end) not in source_periods for cid in ids for start, end in PAIRS):
        status_file(output, SPEC, ["missing_joint_period_support"])
        return
    (history, start_digest), (later, later_digest) = [
        make_features(source_annual, manifest, features, config, year) for year in STARTS
    ]
    for row in history:
        key = row["cell_id"], *PAIRS[0]
        result = target(source_periods[key], config, row["cell_id"] in exclusions[PAIRS[0]])
        result.pop("observed_sensitivity_outcome")
        row.update(result)
    futures = []
    for row in later:
        cid = row["cell_id"]
        result = target(source_periods[cid, *PAIRS[1]], config, cid in exclusions[PAIRS[1]])
        futures.append({"cell_id": cid, "target_year": 2025, **result})
    common = {**identity, "feature": SPEC.feature, "schema_version": 1, "input_manifest_sha256": digest,
              "review_sha256": fingerprint(review) if not manifest["is_fixture"] else None,
              "configuration_sha256": fingerprint(config_path)}
    metadata = {
        "config": config, "feature_provenance": {str(year): {name: [year] for name in FEATURES} for year in STARTS},
        "classification_gates": gates, "distance_input_sha256_by_year": {"2015": start_digest, "2020": later_digest},
        "historical_counts": outcome_counts(history),
    }
    counts = outcome_counts([outcome | {"start_eligible": row["start_eligible"]}
                             for row, outcome in zip(later, futures)])
    write_packets(output, common, history, later, futures, features, metadata, {"target_counts": counts})


def freeze_growth(training, output):
    freeze_backtest(training, output, SPEC, validate_config, validate_provenance)


def evaluate_growth(frozen, outcomes, output):
    evaluate_backtest(frozen, outcomes, output, SPEC, validate_outcome)
