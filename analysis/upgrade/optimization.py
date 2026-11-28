"""F05 budget-constrained screening for field assessment."""

from collections import Counter
from datetime import date
import json
import math

import numpy as np

from analysis.change.grid import fingerprint
from analysis.change.lulc_inputs import YEARS

from .exposure import number
from .facility_exposure import cell_metrics
from .release import load_release, read_csv, staged_output, write_csv, write_json

COMPONENTS = ("exposure", "persistence", "vegetation_deficit")
IDENTITY = ("release_id", "grid_id", "is_fixture")
SCALE = 1_000_000


def validate_config(config):
    budgets = config["budgets"]
    if (config["heat_year"] != 2020 or not config["version"] or not budgets
            or any(type(budget) is not int or budget < 0 for budget in budgets)
            or budgets != sorted(set(budgets)) or type(config["random_seed"]) is not int
            or config["random_seed"] < 0 or not 0 < config["minimum_suitability_coverage"] <= 1):
        raise ValueError("Invalid F05 budget, epoch or coverage configuration")
    weights = config["weights"]
    if "primary" not in weights:
        raise ValueError("A primary utility weight scenario is required")
    for scenario, values in weights.items():
        if (not scenario or set(values) != set(COMPONENTS)
                or any(type(value) not in (int, float) or not 0 <= value <= 1 for value in values.values())
                or not math.isclose(math.fsum(values.values()), 1, abs_tol=1e-12)):
            raise ValueError(f"Invalid utility components or weights: {scenario}")


def keyed_rows(rows, identity, cells):
    result = {}
    for row in rows:
        cell = row["cell_id"]
        if (any(row[key] != str(value) for key, value in identity.items()) or cell not in cells
                or cell in result):
            raise ValueError(f"Mismatched grid, release, fixture identity or duplicate cell: {cell}")
        result[cell] = row
    return result


def load_exposure(path, identity, cell_ids, release_sha):
    manifest_path = path / "exposure_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if (manifest["feature"] != "F02" or any(manifest[key] != value for key, value in identity.items())
            or manifest["input_manifest_sha256"] != release_sha):
        raise ValueError("Exposure input must describe this exact G00 release")
    csv = path / "population_exposure.csv"
    if manifest["files"]["population_exposure.csv"] != fingerprint(csv):
        raise ValueError("Exposure CSV checksum mismatch")
    rows = keyed_rows(read_csv(csv), identity, cell_ids)
    if rows.keys() != cell_ids:
        raise ValueError("Incomplete F02 cell footprint")
    if any((r["heat_year"], r["population_year"]) != ("2020", "2020") for r in rows.values()):
        raise ValueError("F05 requires 2020 heat and population exposure")
    return rows


def load_suitability(path, identity, cell_ids):
    manifest = json.loads(path.read_text())
    if (any(manifest[key] != value for key, value in identity.items())
            or not all(manifest.get(key) for key in ("source_id", "version", "resource_unit", "resource_method"))):
        raise ValueError("Suitability must match the release and declare sources and resource assumptions")
    date.fromisoformat(manifest["observation_date"])
    csv = path.parent / manifest["path"]
    if manifest["sha256"] != fingerprint(csv):
        raise ValueError("Suitability CSV checksum mismatch")
    rows = keyed_rows(read_csv(csv), identity, cell_ids)
    return manifest, rows


def fraction(value):
    val = number(value)
    if val is not None and not 0 <= val <= 1:
        raise ValueError("Expected a fraction in [0, 1]")
    return val


def candidates(exposure, suitability, metrics, identity, source, config):
    records = []
    for cell, heat in sorted(exposure.items()):
        site = suitability.get(cell, {})
        vegetation = fraction(site.get("vegetation_frac"))
        vegetation_support = fraction(site.get("vegetation_valid_frac"))
        water = fraction(site.get("water_frac"))
        water_support = fraction(site.get("water_valid_frac"))
        excluded = site.get("excluded", "")
        if excluded not in ("True", "False", ""):
            raise ValueError(f"Invalid unsuitable flag for {cell}")
        if excluded == "True" and not site.get("excluded_reason"):
            raise ValueError(f"Excluded suitability record requires a reason: {cell}")
        cost = int(site["resource_units"]) if site.get("resource_units") else None
        if cost is not None and cost <= 0:
            raise ValueError(f"Resource requirement must be a positive integer for {cell}")
        frequency = metrics[cell]["hotspot_frequency"]
        score = number(heat["exposure_proxy_person_c"])
        temp, population = number(heat["lst_mean_c"]), number(heat["population_est"])
        if heat["eligible"] not in ("True", "False"):
            raise ValueError(f"Invalid F02 eligibility for {cell}")
        if heat["eligible"] == "True" and (
            score is None or score < 0 or temp is None or population is None or population < 0
        ):
            raise ValueError(f"Invalid scores for eligible exposure cell {cell}")
        reasons = []
        if heat["eligible"] != "True":
            reasons.append("f02_ineligible")
        if frequency is None:
            reasons.append("incomplete_hotspot_history")
        if vegetation is None or (vegetation_support or 0) < config["minimum_suitability_coverage"]:
            reasons.append("insufficient_vegetation_support")
        if water is None or (water_support or 0) < config["minimum_suitability_coverage"]:
            reasons.append("insufficient_water_support")
        elif water > 0:
            reasons.append("mapped_water")
        if excluded == "True":
            reasons.append("source_exclusion")
        if excluded == "" or not site.get("evidence_id"):
            reasons.append("missing_suitability_evidence")
        if cost is None:
            reasons.append("missing_resource_requirement")
        records.append({
            **identity, "cell_id": cell, "heat_year": config["heat_year"], "eligible": not reasons,
            "exclusion_reasons": ";".join(reasons) or None, "source_exclusion_reason": site.get("excluded_reason"),
            "suitability_evidence_id": site.get("evidence_id"), "suitability_source_version": source["version"],
            "exposure_proxy_person_c": score, "f02_unavailable_reason": heat.get("unavailable_reason"),
            "population_est": population, "lst_mean_c": temp,
            "hot_year_count": frequency, "vegetation_frac": vegetation,
            "vegetation_valid_frac": vegetation_support, "water_frac": water, "water_valid_frac": water_support,
            "resource_units": cost, "resource_unit": source["resource_unit"], "feasibility_status": "unverified",
            "recommended_field_check": "Verify planting space, access, ownership and utilities" if not reasons else None,
        })
    return records


def scores_for_scenario(records, scenario, weights, max_exposure):
    for row in records:
        new = {**row, "scenario_id": scenario, "exposure_normalization_max": max_exposure}
        components = dict.fromkeys(COMPONENTS)
        fixed = None
        if row["eligible"]:
            components = {
                "exposure": row["exposure_proxy_person_c"] / max_exposure if max_exposure else 0.0,
                "persistence": row["hot_year_count"] / len(YEARS),
                "vegetation_deficit": 1 - row["vegetation_frac"],
            }
            fixed = round(SCALE * math.fsum(weights[key] * components[key] for key in COMPONENTS))
        yield {**new, **{f"{key}_norm": value for key, value in components.items()},
               **{f"{key}_weight": weights[key] for key in COMPONENTS},
               "utility_integer": fixed, "utility": fixed / SCALE if fixed is not None else None}


def knapsack(eligible, budget):
    """Exactly maximize integer utility, then minimize spend, then prefer earlier IDs."""
    eligible = sorted(eligible, key=lambda row: row["cell_id"])
    limit = min(budget, sum(row["resource_units"] for row in eligible))
    objective = np.full(limit + 1, -1, dtype=np.int64)
    objective[0] = 0
    take = np.zeros((len(eligible), limit + 1), dtype=bool)
    for index in reversed(range(len(eligible))):
        row = eligible[index]
        cost = row["resource_units"]
        if cost > limit or row["utility_integer"] <= 0:
            continue
        previous = objective[:-cost]
        included = np.where(previous >= 0, previous + row["utility_integer"], -1)
        chosen = (included >= 0) & (included >= objective[cost:])
        objective[cost:][chosen] = included[chosen]
        take[index, cost:] = chosen
    current = int(np.argmax(objective))
    selection = []
    for index, row in enumerate(eligible):
        if take[index, current]:
            selection.append(row)
            current -= row["resource_units"]
    return selection


def choose_greedy(ordered, budget):
    selection = []
    for row in ordered:
        cost = row["resource_units"]
        if cost <= budget:
            selection.append(row)
            budget -= cost
    return selection


def allocation_runs(records, budgets, seed):
    eligible = [row for row in records if row["eligible"]]
    eligible.sort(key=lambda r: r["cell_id"])
    ranked = {
        name: sorted(eligible, key=lambda r: (-r[field], r["cell_id"]))
        for name, field in (("hottest_first", "lst_mean_c"), ("most_populated_first", "population_est"),
                            ("exposure_first", "exposure_proxy_person_c"), ("utility_first", "utility_integer"))
    }
    indices = np.random.default_rng(seed).permutation(len(eligible))
    ranked["seeded_random"] = [eligible[i] for i in indices]
    records_out, summaries = [], []
    for budget in budgets:
        optimal = knapsack(eligible, budget)
        compare = {"optimal_knapsack": optimal, **{key: choose_greedy(order, budget) for key, order in ranked.items()}}
        best = sum(row["utility_integer"] for row in optimal)
        for strategy, selection in compare.items():
            selected = {row["cell_id"]: index for index, row in enumerate(selection, 1)}
            spent = sum(row["resource_units"] for row in selection)
            gain = sum(row["utility_integer"] for row in selection)
            if spent > budget or gain > best:
                raise ValueError("Allocation failed its budget or objective reconciliation")
            status = ("no_eligible_candidates" if not eligible else
                      "zero_budget" if budget == 0 else
                      "below_minimum_cost" if not any(r["resource_units"] <= budget for r in eligible) else
                      "optimal" if strategy == "optimal_knapsack" else "baseline")
            summary = {"scenario_id": records[0]["scenario_id"], "strategy": strategy,
                       "budget_resource_units": budget, "cost_resource_units": spent,
                       "selection_count": len(selection), "objective_utility": gain / SCALE,
                       "utility_per_resource_unit": gain / SCALE / spent if spent else None,
                       "objective_deficit_vs_optimum": (best - gain) / SCALE,
                       "optimality_gap": 0 if strategy == "optimal_knapsack" else None,
                       "solver_status": status}
            summaries.append(summary)
            records_out.extend({
                **{key: row[key] for key in IDENTITY}, **summary, "cell_id": row["cell_id"],
                "selected": row["cell_id"] in selected, "selection_rank": selected.get(row["cell_id"]),
                "candidate_resource_units": row["resource_units"], "candidate_utility": row["utility"],
            } for row in eligible)
    return records_out, summaries


def blocked(output, reasons, identity=None):
    with staged_output(output) as stage:
        write_json(stage / "optimization_metrics.json", {
            **(identity or {}), "feature": "F05", "validation_status": "blocked", "unavailable_reasons": reasons,
        })


def valid_review(path, exposure_sha, suitability_sha):
    review = json.loads(path.read_text())
    if (review.get("validation_status") != "validated" or not review.get("reviewer") or not review.get("evidence")
            or review.get("exposure_manifest_sha256") != exposure_sha
            or review.get("suitability_manifest_sha256") != suitability_sha):
        raise ValueError("F05 review must validate the exact F02 and suitability packages")


def run_optimization(release_path, exposure_path, suitability_path, config_path, output, review=None):
    config = json.loads(config_path.read_text())
    validate_config(config)
    manifest_path = release_path / "release_manifest.json"
    f02_manifest = exposure_path / "exposure_manifest.json"
    missing = [reason for path, reason in (
        (manifest_path, "missing_g00_release"), (f02_manifest, "missing_f02_exposure_release"),
        (suitability_path, "missing_suitability_and_resource_inventory")
    ) if not path.is_file()]
    if missing:
        blocked(output, missing)
        return
    manifest, geometry, annual, _ = load_release(release_path)
    identity = {key: manifest[key] for key in IDENTITY}
    cell_ids = {feature["properties"]["cell_id"] for feature in geometry}
    g00_sha = fingerprint(manifest_path)
    exposure = load_exposure(exposure_path, identity, cell_ids, g00_sha)
    source, suitability = load_suitability(suitability_path, identity, cell_ids)
    exposure_sha, suitability_sha = fingerprint(f02_manifest), fingerprint(suitability_path)
    real = not manifest["is_fixture"]
    if real:
        if review is None or not review.is_file():
            blocked(output, ["missing_f02_and_suitability_review"], identity)
            return
        valid_review(review, exposure_sha, suitability_sha)
    metrics = cell_metrics(annual, config["heat_year"], vegetation_allowed=False)
    if metrics.keys() != cell_ids:
        raise ValueError("Missing 2020 observations from the analytical release")
    records = candidates(exposure, suitability, metrics, identity, source, config)
    eligible = [row for row in records if row["eligible"]]
    if real and not eligible:
        blocked(output, ["no_eligible_cells_with_reviewed_inputs"], identity)
        return
    max_exposure = max((row["exposure_proxy_person_c"] for row in eligible), default=0.0)
    candidate_rows, allocations, summaries = [], [], []
    for scenario, weights in config["weights"].items():
        scored = list(scores_for_scenario(records, scenario, weights, max_exposure))
        candidate_rows.extend(scored)
        rows, totals = allocation_runs(scored, config["budgets"], config["random_seed"])
        allocations.extend(rows)
        summaries.extend(totals)
    conditions = Counter(reason for row in records if not row["eligible"]
                         for reason in row["exclusion_reasons"].split(";"))
    selected = {}
    for row in allocations:
        if row["strategy"] == "optimal_knapsack" and row["selected"]:
            selected.setdefault(row["cell_id"], []).append({
                key: row[key] for key in ("scenario_id", "budget_resource_units", "candidate_utility",
                                          "candidate_resource_units", "selection_rank")
            })
    status = "not_evaluated" if real else "experimental"
    allocation_fields = (*IDENTITY, *summaries[0], "cell_id", "selected", "selection_rank",
                         "candidate_resource_units", "candidate_utility")
    with staged_output(output) as stage:
        write_csv(stage / "intervention_candidates.csv", candidate_rows, list(candidate_rows[0]))
        write_csv(stage / "intervention_allocations.csv", allocations, allocation_fields)
        write_json(stage / "intervention_screening.geojson", {
            "type": "FeatureCollection", "features": [
                {**feature, "properties": {**feature["properties"],
                                             "feasibility_status": "unverified",
                                             "optimal_allocations": selected[feature["properties"]["cell_id"]]}}
                for feature in geometry if feature["properties"]["cell_id"] in selected
            ]})
        write_json(stage / "optimization_metrics.json", {
            **identity, "feature": "F05", "validation_status": status, "configuration": config,
            "candidate_cells": len(records), "eligible_cells": len(eligible),
            "excluded_cells": len(records) - len(eligible), "exclusion_counts": dict(sorted(conditions.items())),
            "eligible_exposure_max_person_c": max_exposure, "resource_unit": source["resource_unit"],
            "resource_method": source["resource_method"], "allocation_runs": summaries,
            "solver": "Exact integer 0–1 knapsack by dynamic programming",
            "objective_scale": SCALE,
            "solver_ties": "Lowest total resource use, then first differing selected cell ID",
            "uniform_resource_costs": len({r["resource_units"] for r in eligible}) == 1,
            "limitations": [
                "Screening locations for field assessment with unverified site feasibility.",
                "Resource units and utility weights are scenario assumptions.",
                "Utility compares prioritisation rules on the declared objective and does not estimate cooling.",
                "All baselines skip candidates that exceed their remaining budget.",
            ],
        })
        write_json(stage / "optimization_manifest.json", {
            **identity, "feature": "F05", "schema_version": 1, "validation_status": status,
            "configuration_sha256": fingerprint(config_path), "input_manifest_sha256": g00_sha,
            "exposure_manifest_sha256": exposure_sha, "suitability_manifest_sha256": suitability_sha,
            "review_sha256": fingerprint(review) if real else None,
            "implementation_sha256": fingerprint(__file__),
            "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())},
        })
