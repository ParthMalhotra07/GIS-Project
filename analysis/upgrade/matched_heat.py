"""F03 deterministic observational matches on joint LULC/LST pixels."""

import json
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import LineString, mapping, shape

from analysis.change.grid import fingerprint

from .growth_backtest import read_period_review
from .release import load_release, staged_output, write_csv, write_json

FIELDS = ("cell_id", "reference_cell_id", "status", "reason", "joint_valid_frac",
          "reference_joint_valid_frac", "joint_valid_pixels", "reference_joint_valid_pixels",
          "start_veg_frac", "reference_start_veg_frac", "start_lst_c", "reference_start_lst_c",
          "veg_to_built_frac", "distance_m", "delta_converted_c", "delta_reference_c", "matched_difference_c")


def match_cells(rows, coordinates, excluded, cfg, classification=None):
    classification = classification or rows
    refs, candidates = [], []

    def converted(record):
        return (record["start_veg_frac"] is not None and record["start_veg_frac"] >= cfg["vegetation"]
                and record["delta_built_frac"] >= cfg["gain_loss"]
                and -record["delta_veg_frac"] >= cfg["gain_loss"]
                and record["veg_to_built_frac"] >= cfg["conversion"])

    for cell, row in sorted(rows.items()):
        if (cell not in excluded and (row["joint_valid_frac"] or 0) >= cfg["coverage"]
                and row["start_lst_c"] is not None and row["start_veg_frac"] >= cfg["vegetation"]
                and row["end_veg_frac"] >= cfg["vegetation"]
                and max(abs(row["delta_veg_frac"]), abs(row["delta_built_frac"])) <= cfg["stability"]
                and row["veg_persistence_frac"] >= cfg["persistence"]):
            refs.append(cell)
        if converted(row) or converted(classification[cell]):
            candidates.append((cell, row, converted(row)))
    tree = cKDTree([coordinates[cell] for cell in refs]) if refs else None
    used, output = set(), []
    for cell, row, conversion in candidates:
        entry = dict.fromkeys(FIELDS)
        entry.update(cell_id=cell, status="unmatched", joint_valid_frac=row["joint_valid_frac"],
                     joint_valid_pixels=row["joint_valid_pixels"], start_veg_frac=row["start_veg_frac"],
                     start_lst_c=row["start_lst_c"], veg_to_built_frac=row["veg_to_built_frac"])
        if cell in excluded or not conversion or (row["joint_valid_frac"] or 0) < cfg["coverage"]:
            entry.update(status="excluded", reason="classification_qa_excluded" if cell in excluded
                         else "insufficient_joint_conversion_or_thermal_support")
        else:
            options = []
            for index in tree.query_ball_point(coordinates[cell], cfg["distance_m"]) if tree else []:
                ref = refs[index]
                if ref == cell:
                    continue
                candidate = rows[ref]
                veg = abs(row["start_veg_frac"] - candidate["start_veg_frac"])
                lst = abs(row["start_lst_c"] - candidate["start_lst_c"])
                if veg <= cfg["vegetation_caliper"] and lst <= cfg["lst_caliper_c"]:
                    distance = float(np.linalg.norm(np.asarray(coordinates[cell]) - coordinates[ref]))
                    score = (veg/cfg["vegetation_caliper"])**2 + (lst/cfg["lst_caliper_c"])**2
                    options.append((score, ref, distance))
            available = sorted(option for option in options if option[1] not in used)
            if not available:
                entry["reason"] = "references_already_used" if options else "no_reference_within_calipers"
            else:
                _, ref, distance = available[0]
                used.add(ref)
                matched = rows[ref]
                entry.update(status="matched", reference_cell_id=ref, distance_m=distance,
                             reference_joint_valid_frac=matched["joint_valid_frac"],
                             reference_joint_valid_pixels=matched["joint_valid_pixels"],
                             reference_start_veg_frac=matched["start_veg_frac"], reference_start_lst_c=matched["start_lst_c"],
                             delta_converted_c=row["delta_lst_c"], delta_reference_c=matched["delta_lst_c"],
                             matched_difference_c=row["delta_lst_c"] - matched["delta_lst_c"])
        output.append(entry)
    return output, len(refs)


def run_matched(release, config, output, review=None, thermal_review=None):
    settings = json.loads(config.read_text())
    period = tuple(settings["period"])
    scenarios = settings["scenarios"]
    if len(period) != 2 or period[0] >= period[1] or "primary" not in scenarios:
        raise ValueError("Require one forward observation period and a primary scenario")
    for cfg in scenarios.values():
        if any(not 0 < cfg[key] <= 1 for key in ("coverage", "vegetation", "gain_loss", "conversion", "stability", "persistence", "vegetation_caliper")) or any(not 0 < cfg[key] < float("inf") for key in ("lst_caliper_c", "distance_m")):
            raise ValueError("Invalid matching support, distance or calipers")
    path = release / "release_manifest.json"
    def block(reason):
        with staged_output(output) as stage:
            write_json(stage / "matched_heat_summary.json", {"feature": "F03", "validation_status": "blocked", "reason": reason})
    if not path.is_file():
        block("missing_joint_release")
        return
    manifest, geometry, _, periods = load_release(release)
    sha = fingerprint(path)
    identity = {key: manifest[key] for key in ("grid_id", "release_id", "is_fixture")}
    ids = {f["properties"]["cell_id"] for f in geometry}
    gates, _ = read_period_review(review, manifest, sha, ids, (period,))
    if gates is None:
        block("classification_validation")
        return
    if not manifest["is_fixture"]:
        if thermal_review is None or not thermal_review.is_file():
            block("thermal_period_review")
            return
        evidence = json.loads(thermal_review.read_text())
        if not (evidence.get("input_manifest_sha256") == sha and evidence.get("period") == list(period)
                and evidence.get("validation_status") == "validated" and evidence.get("evidence") and evidence.get("reviewer")):
            raise ValueError("Thermal review must validate comparable observations on this release and period")
    pair = {row["cell_id"]: row for row in periods if row["support_id"] == "lulc_lst_pair"
            and (row["period_start"], row["period_end"]) == period}
    if not pair or not any(r["delta_lst_c"] is not None for r in pair.values()):
        block("missing_joint_thermal_support")
        return
    classifications = {r["cell_id"]: r for r in periods if r["support_id"] == "lulc_pair"
                       and (r["period_start"], r["period_end"]) == period}
    project = Transformer.from_crs(4326, manifest["crs"], always_xy=True)
    inverse = Transformer.from_crs(manifest["crs"], 4326, always_xy=True)
    from shapely import transform
    coords = {f["properties"]["cell_id"]: tuple(transform(shape(f["geometry"]), project.transform,
              interleaved=False).centroid.coords[0]) for f in geometry}
    results, summary, features = [], {}, []
    by_cell = {f["properties"]["cell_id"]: f["geometry"] for f in geometry}
    for name, cfg in scenarios.items():
        matches, n_refs = match_cells(pair, coords, gates[period], cfg, classifications)
        keys = dict(**identity, period_start=period[0], period_end=period[1], match_config_id=name)
        matched = [row for row in matches if row["status"] == "matched"]
        values = [row["matched_difference_c"] for row in matched]
        summary[name] = {
            "candidate_count": len(matches), "eligible_references": n_refs, "matched_count": len(matched),
            "unmatched_count": sum(r["status"] == "unmatched" for r in matches),
            "excluded_count": sum(r["status"] == "excluded" for r in matches),
            "median_c": float(np.median(values)) if values else None,
            "iqr_c": np.quantile(values, [.25, .75]).tolist() if values else None,
            "median_distance_m": float(np.median([r["distance_m"] for r in matched])) if matched else None,
            "mean_absolute_baseline_difference": {
                key: float(np.mean([abs(r[key]-r["reference_"+key]) for r in matched])) if matched else None
                for key in ("start_veg_frac", "start_lst_c")},
            "mean_pair_minimum_coverage": float(np.mean([min(r["joint_valid_frac"], r["reference_joint_valid_frac"])
                                                        for r in matched])) if matched else None,
            "examples": {
                "nearest_median": min(matched, key=lambda r: (abs(r["matched_difference_c"] - np.median(values)), r["cell_id"]))["cell_id"] if matched else None,
                "negative": next((r["cell_id"] for r in matched if r["matched_difference_c"] < 0), None),
                "support_limited": next((r["cell_id"] for r in matches if r["status"] == "excluded"), None),
            },
        }
        for row in matches:
            results.append({**keys, **row})
            ref = row["reference_cell_id"]
            geom = (mapping(LineString([inverse.transform(*coords[row["cell_id"]]), inverse.transform(*coords[ref])]))
                    if ref else by_cell[row["cell_id"]])
            features.append({"type": "Feature", "geometry": geom, "properties": results[-1]})
    status = "experimental" if identity["is_fixture"] else "not_evaluated"
    with staged_output(output) as stage:
        write_csv(stage / "matched_heat.csv", results, (*identity, "period_start", "period_end", "match_config_id", *FIELDS))
        write_json(stage / "matched_heat.geojson", {"type": "FeatureCollection", "features": features})
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        fig = Figure(figsize=(7, 4), layout="constrained")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        for scenario in scenarios:
            values = [row["matched_difference_c"] for row in results
                      if row["match_config_id"] == scenario and row["status"] == "matched"]
            if values:
                ax.hist(values, bins="auto", alpha=.5, label=scenario)
        if ax.patches:
            ax.legend()
        else:
            ax.text(.5, .5, "No matched pairs", ha="center", transform=ax.transAxes)
        ax.set(xlabel="Converted minus reference LST change (°C)", ylabel="Pairs",
               title="Synthetic fixture" if identity["is_fixture"] else "Matched surface-temperature changes")
        fig.savefig(stage / "matched_heat_distribution.png", dpi=150)
        write_json(stage / "matched_heat_summary.json", {**identity, "validation_status": status, "configuration": settings,
                   "scenarios": summary, "uncertainty": "descriptive only; spatially dependent pairs",
                   "limitations": ["Observational comparisons remain subject to weather, classification error, spillovers and unmeasured factors."]})
        write_json(stage / "matched_heat_manifest.json", {**identity, "feature": "F03", "validation_status": status,
                   "input_manifest_sha256": sha, "configuration_sha256": fingerprint(config),
                   "classification_review_sha256": fingerprint(review) if not manifest["is_fixture"] else None,
                   "thermal_review_sha256": fingerprint(thermal_review) if not manifest["is_fixture"] else None,
                   "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())}})
