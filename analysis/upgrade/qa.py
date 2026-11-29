"""Screen mapped changes and publish explicit period-level evidence gates."""

from collections import Counter, defaultdict
import json
import math
from operator import gt, lt
from pathlib import Path

from analysis.change.grid import fingerprint

from .features import CLASSES, INDICES
from .release import load_release, staged_output, write_csv, write_json


CONFIG_FIELDS = {
    "minimum_joint_valid_frac", "large_built_loss_frac", "built_reversal_high_frac",
    "built_reversal_low_frac", "reversal_veg_min_frac", "index_min", "index_max",
}
IDENTITY = ("release_id", "grid_id", "is_fixture", "cell_id")
FLAG_FIELDS = (*IDENTITY, "period_start", "period_middle", "period_end", "support_id",
               "flag_code", "severity", "observed_value", "threshold", "reference_source",
               "reference_version", "review_status", "reason")


def validate_config(config):
    if not config.get("version") or not CONFIG_FIELDS <= config.keys():
        raise ValueError("Incomplete QA configuration")
    if any(type(config[key]) not in (float, int) or not math.isfinite(config[key]) for key in CONFIG_FIELDS):
        raise ValueError("Finite QA thresholds required")
    if (any(not 0 <= config[key] <= 1 for key in CONFIG_FIELDS if key.endswith("_frac"))
            or config["built_reversal_low_frac"] >= config["built_reversal_high_frac"]
            or config["index_min"] >= config["index_max"]):
        raise ValueError("Invalid QA screening thresholds")


def flag(row, code, severity, reason, observed=None, threshold=None, *, year=None):
    return {
        **{key: row[key] for key in IDENTITY},
        "period_start": year if year is not None else row["period_start"],
        "period_middle": row.get("period_middle"),
        "period_end": year if year is not None else row["period_end"],
        "support_id": "annual" if year is not None else row["support_id"],
        "flag_code": code, "severity": severity, "observed_value": observed,
        "threshold": threshold, "reference_source": None, "reference_version": None,
        "review_status": "unreviewed", "reason": reason,
    }


def screen(annual, periods, cfg):
    flags = []
    pair_totals = defaultdict(lambda: defaultdict(float))
    for row in annual:
        year = int(row["year"])
        for reason in row["unavailable_reason"].split(";"):
            if reason:
                code = "missing_input" if reason.startswith("missing_band:") else "no_valid_annual_pixels"
                flags.append(flag(row, code, "data_gap", reason, year=year))
        for name in INDICES:
            for end, limit, compare in (("min", cfg["index_min"], lt), ("max", cfg["index_max"], gt)):
                value = row[f"{name}_{end}"]
                if value != "" and compare(float(value), limit):
                    flags.append(flag(row, f"{name}_{end}_out_of_range", "review",
                                      "Raw ratio retained; investigate reflectance and denominator",
                                      float(value), limit, year=year))
    for row in periods:
        basis = row["support_id"]
        if basis == "lulc_lst_pair":
            continue
        coverage = row["joint_valid_frac"]
        minimum = cfg["minimum_joint_valid_frac"]
        if coverage is None or coverage == 0 or coverage < minimum:
            flags.append(flag(row, "insufficient_joint_lulc", "data_gap",
                              row["unavailable_reason"] or "Joint coverage below screening minimum",
                              coverage, minimum))
            continue
        if basis == "lulc_pair":
            if row["delta_built_frac"] <= -cfg["large_built_loss_frac"]:
                flags.append(flag(row, "large_built_loss", "review",
                                  "Mapped built-up decline on common pixels",
                                  -row["delta_built_frac"], cfg["large_built_loss_frac"]))
        else:
            high = cfg["built_reversal_high_frac"]
            low = cfg["built_reversal_low_frac"]
            if (min(row["start_built_frac"], row["end_built_frac"]) >= high
                    and row["middle_built_frac"] <= low
                    and row["middle_veg_frac"] >= cfg["reversal_veg_min_frac"]):
                flags.append(flag(row, "built_vegetation_built_reversal", "review",
                                  "Built-dominant endpoints and vegetated middle on the same pixels",
                                  row["middle_built_frac"], low))
    # Disappearance is a scope-wide signal over all observed pair support, including
    # low-coverage cells. Restricting it to eligible cells could hide rare classes.
    for row in periods:
        if row["support_id"] != "lulc_pair" or not row["joint_valid_area_m2"]:
            continue
        pair = row["period_start"], row["period_end"]
        for name in CLASSES:
            for endpoint in ("start", "end"):
                pair_totals[pair][endpoint, name] += row["joint_valid_area_m2"] * row[f"{endpoint}_{name}_frac"]
    aoi_flags = [
        {"period_start": pair[0], "period_end": pair[1], "flag_code": "mapped_class_disappearance",
         "class": name, "start_area_m2": areas["start", name], "end_area_m2": 0.0,
         "review_status": "unreviewed"}
        for pair, areas in sorted(pair_totals.items()) for name in CLASSES
        if areas["start", name] > 0 and areas["end", name] == 0
    ]
    return sorted(flags, key=lambda row: (
        row["cell_id"], row["period_start"], row["period_end"], row["flag_code"])), aoi_flags


def run_qa(release_path, config_path, output):
    manifest, geom, annual, periods = load_release(release_path)
    config_path = Path(config_path)
    cfg = json.loads(config_path.read_text())
    validate_config(cfg)
    flags, aoi_flags = screen(annual, periods, cfg)
    identity = {key: manifest[key] for key in IDENTITY[:-1]}
    years = manifest["years"]
    gates = []
    for start, end in zip(years, years[1:]):
        rows = [row for row in periods if row["support_id"] == "lulc_pair"
                and (row["period_start"], row["period_end"]) == (start, end)]
        eligible = sum((row["joint_valid_frac"] or 0) > 0 and
                       row["joint_valid_frac"] >= cfg["minimum_joint_valid_frac"] for row in rows)
        gates.append({
            "period_start": start, "period_end": end, "status": "blocked",
            "reason": "fixture_only" if manifest["is_fixture"] else "independent_classification_validation_missing",
            "eligible_screening_cells": eligible, "excluded_cells": len(rows) - eligible,
            "independent_class_support": None, "independent_transition_support": None,
        })
    by_cell = defaultdict(list)
    for row in flags:
        by_cell[row["cell_id"]].append(row["flag_code"])
    findings = "fixture_only" if manifest["is_fixture"] else "independent_reference_unavailable"
    with staged_output(output) as stage:
        write_csv(stage / "qa_flags.csv", flags, FLAG_FIELDS)
        write_csv(stage / "reference_audit.csv", [], (*IDENTITY, "period_start", "period_end",
                  "stratum", "selection_probability", "source", "source_version", "observation_date",
                  "reviewer", "confidence", "mapped_class", "reference_class", "mapped_transition",
                  "reference_transition", "review_status"))
        write_json(stage / "classification_qa_metrics.json", {
            **identity, "validation_status": "blocked", "unavailable_reason": findings,
            "thresholds": cfg, "flag_counts": dict(sorted(Counter(row["flag_code"] for row in flags).items())),
            "aoi_flags": aoi_flags, "period_gates": gates, "independent_accuracy_metrics": None,
        })
        write_json(stage / "anomalies.geojson", {"type": "FeatureCollection", "features": [
            {**feature, "properties": {**feature["properties"],
                                       "flag_codes": sorted(set(by_cell[cell]))}}
            for feature in geom if (cell := feature["properties"]["cell_id"]) in by_cell
        ]})
        (stage / "qa_report.md").write_text(
            f"# Classification screening for {manifest['release_id']}\n\n"
            f"Independent validation is blocked ({findings}). "
            f"The run recorded {len(flags)} cell flags and {len(aoi_flags)} scope-wide class flags. "
            "Flags identify locations for review. Class and transition accuracy require independent "
            "dated reference interpretations and a preapproved sampling and acceptance protocol.\n"
        )
        write_json(stage / "qa_manifest.json", {
            **identity, "schema_version": 1, "feature": "F01", "validation_status": "blocked",
            "configuration_sha256": fingerprint(config_path),
            "implementation_sha256": fingerprint(Path(__file__)),
            "input_manifest_sha256": fingerprint(Path(release_path) / "release_manifest.json"),
            "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())},
        })
