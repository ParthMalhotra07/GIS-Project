#!/usr/bin/env python3
"""Record-level lineage and support cross-check for the issue #9 integration inputs.

Compares only repository records (no Earth Engine, no private arrays):
  shared_contract_v2  manifests/dayal_shared_contract_v2.csv, results/prep/shared_contract_v2/scenes.csv
  lulc_v8             results/lulc/release/lulc_v8/manifest.csv
  thermal stats v2    results/thermal/release/navya_thermal_stats_v2_shared_contract_v2_lulc_v8/
It verifies declared lineage and support; it does not re-open assets, does not
replace Pulkit's spatial QA, and records no producer sign-off or team acceptance.

    python analysis/integration_provenance/check_lineage.py          # writes lineage_check.json
    python analysis/integration_provenance/check_lineage.py --check  # exit 1 on failure
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/integration/provenance_v1/lineage_check.json"
DAYAL = ROOT / "manifests/dayal_shared_contract_v2.csv"
SCENES = ROOT / "results/prep/shared_contract_v2/scenes.csv"
LULC = ROOT / "results/lulc/release/lulc_v8/manifest.csv"
THERMAL = ROOT / "results/thermal/release/navya_thermal_stats_v2_shared_contract_v2_lulc_v8"
COMMITS = {"shared_contract_v2": "af31de4c27a9d521ec47ca04b4d5f7f16469209e",
           "lulc_v8": "4c0674800e4419725ca8f819c0e81505954f8ff3",
           "thermal_stats_v2": "5b7141b9d6578b5b7ee052e1bed5c76039d0c3d6"}
YEARS = (2005, 2010, 2015, 2020, 2025)
ELIGIBLE = 1_202_707
CELLS = 12_320


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def check() -> dict:
    dayal, scenes, lulc = read(DAYAL), read(SCENES), read(LULC)
    t_inputs = read(THERMAL / "inputs.csv")
    t_release = json.loads((THERMAL / "release.json").read_text(encoding="utf-8"))
    results, failures = {}, []

    def record(name, ok, detail):
        results[name] = {"pass": bool(ok), "detail": detail}
        if not ok:
            failures.append(name)

    record("producing_commits",
           {r["commit"] for r in dayal} == {COMMITS["shared_contract_v2"]}
           and {r["commit"] for r in lulc} == {COMMITS["lulc_v8"]}
           and t_release["producing_commit"] == COMMITS["thermal_stats_v2"]
           and {r["source_producing_commit"] for r in t_inputs} == {COMMITS["shared_contract_v2"]}
           and {r["lulc_producing_commit"] for r in t_inputs} == {COMMITS["lulc_v8"]},
           COMMITS)

    stacks = {(int(r["year"]), r["variant"]): r for r in dayal if r["product"] == "stack"}
    qas = {(int(r["year"]), r["variant"]) for r in dayal if r["product"] == "qa"}
    classes = {(int(r["year"]), r["variant"]): r for r in lulc}
    variants = sorted(stacks)
    record("variant_inventory",
           set(stacks) == set(classes) == qas and {k for k in stacks if k[0] == 2025} ==
           {(2025, "primary"), (2025, "l8_only"), (2025, "l9_only")},
           {"stack_qa_class_variants": [f"{y}/{v}" for y, v in variants],
            "thermal_v2_years": sorted(int(r["year"]) for r in t_inputs),
            "thermal_v2_variants": "primary only (statistics release; no L8-only/L9-only environmental arrays)"})

    links = []
    for r in t_inputs:
        y = int(r["year"])
        ok = (r["source_stack_asset"] == stacks[(y, "primary")]["asset_uri"]
              and r["lulc_asset"] == classes[(y, "primary")]["asset_uri"])
        links.append({"year": y, "stack_matches_shared_v2": r["source_stack_asset"] == stacks[(y, "primary")]["asset_uri"],
                      "class_matches_lulc_v8": r["lulc_asset"] == classes[(y, "primary")]["asset_uri"], "ok": ok})
    for (y, v), r in classes.items():
        src = json.loads(r["shared_grid_release_id"])
        links.append({"year": y, "variant": v, "lulc_v8_source_stack_matches_shared_v2":
                      src["asset_uri"] == stacks[(y, v)]["asset_uri"] and src["commit"] == COMMITS["shared_contract_v2"],
                      "ok": src["asset_uri"] == stacks[(y, v)]["asset_uri"] and src["commit"] == COMMITS["shared_contract_v2"]})
    record("asset_links", all(x["ok"] for x in links), links)

    by_scene = defaultdict(set)
    for s in scenes:
        by_scene[(int(s["year"]), s["variant"])].add(s["LANDSAT_PRODUCT_ID"])
    scene_rows = []
    for (y, v), r in sorted(classes.items()):
        mapped = set(json.loads(r["scene_ids"]))
        scene_rows.append({"year": y, "variant": v, "lulc_v8_scenes": len(mapped),
                           "shared_v2_scenes": len(by_scene[(y, v)]),
                           "dayal_scene_count": int(stacks[(y, v)]["scene_count"]),
                           "identical": mapped == by_scene[(y, v)] and len(mapped) == int(stacks[(y, v)]["scene_count"])})
    for r in t_inputs:
        y = int(r["year"])
        scene_rows.append({"year": y, "variant": "primary", "thermal_v2_scene_count": int(r["source_scene_count"]),
                           "identical": int(r["source_scene_count"]) == len(by_scene[(y, "primary")])})
    record("scene_lineage", all(x["identical"] for x in scene_rows), scene_rows)

    window_rows, april_2010 = [], {}
    for (y, v), r in sorted(classes.items()):
        dates = json.loads(r["scene_dates"])
        ok = (r["start_inclusive"] == f"{y}-01-01" and r["end_exclusive"] == f"{y}-05-01"
              and stacks[(y, v)]["start_inclusive"] == f"{y}-01-01" and stacks[(y, v)]["end_exclusive"] == f"{y}-05-01"
              and all(f"{y}-01-01" <= d < f"{y}-05-01" for d in dates))
        window_rows.append({"year": y, "variant": v, "ok": ok, "first": min(dates), "last": max(dates)})
        if y == 2010:
            april_2010["lulc_v8"] = sum(d[5:7] == "04" for d in dates)
    april_2010["shared_v2"] = sum(s["acquisition_utc"][:7] == "2010-04" for s in scenes)
    t_window_ok = all(r["start_inclusive"] == f"{r['year']}-01-01" and r["end_exclusive"] == f"{r['year']}-05-01"
                      for r in t_inputs)
    record("fixed_window_jan1_to_may1_exclusive", all(x["ok"] for x in window_rows) and t_window_ok, window_rows)
    record("no_april_2010_scenes", april_2010 == {"lulc_v8": 0, "shared_v2": 0}, april_2010)

    den = t_release["eligible_denominator_reconciliation"]
    support = {f"{y}/{v}": {"eligible": int(r["eligible_aoi_pixel_centers"]), "class_valid": int(r["valid_pixel_count"])}
               for (y, v), r in sorted(classes.items())}
    record("support_denominators",
           den == {"cells": CELLS, "eligible_pixel_total": ELIGIBLE, "cell_mismatches": 0}
           and all(s["eligible"] == ELIGIBLE and s["class_valid"] <= ELIGIBLE for s in support.values()),
           {"thermal_v2_reconciliation": den, "lulc_v8_class_support": support,
            "common_2025_three_way_support": int(classes[(2025, "primary")]["common_valid_pixel_count"] or 0)})

    record("coverage_rules_declared",
           "50%" in t_release["retained_cell_rule"],
           {"thermal_v2_retained_cell_rule": t_release["retained_cell_rule"],
            "historic_hotspot_rule": "50% (unchanged)",
            "new_matched_period_rule": "80% primary with 50%/90% sensitivity (issue #9); applies to new spatial QA, "
                                       "not to the published thermal statistics"})
    return {"status": "pass" if not failures else "fail", "failures": failures, "checks": results,
            "scope": "repository records only; assets not re-opened; no producer sign-off, team acceptance or "
                     "independent review is implied",
            "not_verified_here": ["class-valid vs optical-QA agreement (recorded by the v8 EE reopen review)",
                                  "per-cell spatial reconciliation on arrays (Pulkit, issue #9)",
                                  "environmental arrays for 2025 L8-only/L9-only (not produced by thermal v2)"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = check()
    if not args.check:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "failures": report["failures"]}, indent=2))
    raise SystemExit(0 if report["status"] == "pass" else 1)


if __name__ == "__main__":
    main()
