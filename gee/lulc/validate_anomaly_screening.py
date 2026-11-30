#!/usr/bin/env python3
"""Validate the AI-assisted anomaly screening record against the generated sample.

Read-only with respect to maps and labels. Checks the filled record
(anomaly_screening_v1/screening_results.csv) against:
  * the generated PR #10 sample (anomaly_screening_sample.csv): ids, order,
    strata, transition codes, map classes and exact coordinates;
  * an independent Code Editor draw with the same seed (independent_draw_raw.csv):
    coordinates, map classes and pixel indices;
  * the confirmed grid: cell row/column recomputed from lon/lat with pyproj.
Then recomputes the screening counts and flags capture-date problems.

    python gee/lulc/validate_anomaly_screening.py            # writes validation.json
    python gee/lulc/validate_anomaly_screening.py --check    # exit 1 on any failure
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REL = ROOT / "results/lulc/release/lulc_v8"
SAMPLE = REL / "anomaly_screening_sample.csv"
V1 = REL / "anomaly_screening_v1"
RESULTS = V1 / "screening_results.csv"
DRAW = V1 / "independent_draw_raw.csv"
OUT = V1 / "validation.json"

STRATA = {"builtup_to_vegetation": 12, "water_to_nonwater": 8,
          "stable_builtup_control": 5, "stable_vegetation_control": 5}
# Actual map transition codes allowed per stratum (water pools 41/42/43).
STRATUM_CODES = {"builtup_to_vegetation": {12}, "water_to_nonwater": {41, 42, 43},
                 "stable_builtup_control": {11}, "stable_vegetation_control": {22}}
SOURCE = re.compile(r"^Esri World Imagery Wayback release (\d{4}-\d{2}-\d{2}) \(release (\d+)\); "
                    r"(Maxar|Vantor) (\S+) (\d+(?:\.\d+)?) m$")
RESULT_VALUES = {"supported", "contradicted", "uncertain"}
CLASSES = {"built-up", "vegetation", "agriculture/barren", "water", "unclear"}
SAMPLE_FIELDS = ["sample_id", "stratum", "map_transition_code", "map_class_2020",
                 "map_class_2025", "longitude", "latitude", "target_years"]
FILLED_FIELDS = ["imagery_2020_date", "imagery_2025_date", "source_2020", "source_2025",
                 "ai_class_2020", "ai_class_2025", "confidence", "visual_evidence",
                 "limitations", "screening_result"]
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def cell_from_lonlat(lon: float, lat: float, grid: dict) -> tuple[int, int]:
    from pyproj import Transformer
    x, y = Transformer.from_crs("EPSG:4326", grid["crs"], always_xy=True).transform(lon, lat)
    t = grid["transform"]
    return math.floor((y - t[5]) / t[4]), math.floor((x - t[2]) / t[0])


def counts(rows: list[dict]) -> dict:
    by = {s: {r: 0 for r in sorted(RESULT_VALUES)} for s in STRATA}
    for row in rows:
        by[row["stratum"]][row["screening_result"]] += 1
    controls = {r: by["stable_builtup_control"][r] + by["stable_vegetation_control"][r] for r in sorted(RESULT_VALUES)}
    changes = {r: by["builtup_to_vegetation"][r] + by["water_to_nonwater"][r] for r in sorted(RESULT_VALUES)}
    overall = dict(Counter(row["screening_result"] for row in rows))
    return {"by_stratum": by, "anomaly_changes_n20": changes, "stable_controls_n10": controls,
            "overall_n30": {r: overall.get(r, 0) for r in sorted(RESULT_VALUES)}}


def validate() -> dict:
    grid = json.loads((ROOT / "config/grid.json").read_text(encoding="utf-8"))
    sample, results, draw = read(SAMPLE), read(RESULTS), read(DRAW)
    errors, warnings = [], []

    ids = [r["sample_id"] for r in results]
    if len(results) != 30 or len(set(ids)) != 30:
        errors.append(f"expected 30 unique sample_id, got {len(results)} rows / {len(set(ids))} unique")
    if Counter(r["stratum"] for r in results) != Counter(STRATA):
        errors.append(f"stratum sizes {dict(Counter(r['stratum'] for r in results))} != {STRATA}")
    if [r["sample_id"] for r in sample] != ids:
        errors.append("sample_id order differs from the generated sample")

    for s, r in zip(sample, results):
        for f in SAMPLE_FIELDS:
            if s[f] != r[f]:
                errors.append(f"{r['sample_id']}: {f} differs from generated sample ({s[f]!r} vs {r[f]!r})")
        for f in FILLED_FIELDS[:-1]:
            if s.get(f, ""):
                warnings.append(f"{s['sample_id']}: generated sample already has {f} filled")
        if int(r["map_transition_code"]) != 10 * int(r["map_class_2020"]) + int(r["map_class_2025"]):
            errors.append(f"{r['sample_id']}: transition code inconsistent with map classes")
        if int(r["map_transition_code"]) not in STRATUM_CODES.get(r["stratum"], set()):
            errors.append(f"{r['sample_id']}: transition code {r['map_transition_code']} not allowed for {r['stratum']}")

    if len(draw) != len(results):
        errors.append(f"independent draw has {len(draw)} rows")
    for d, r in zip(draw, results):
        sid = r["sample_id"]
        if abs(float(d["longitude"]) - float(r["longitude"])) > 1e-9 or abs(float(d["latitude"]) - float(r["latitude"])) > 1e-9:
            errors.append(f"{sid}: coordinates differ from independent draw")
        if (d["lulc_2020"], d["lulc_2025"]) != (r["map_class_2020"], r["map_class_2025"]):
            errors.append(f"{sid}: map classes differ from independent draw")
        # pixelCoordinates() output is grid pixel indices, not metres.
        if (math.floor(float(d["y"])), math.floor(float(d["x"]))) != (int(r["cell_row"]), int(r["cell_col"])):
            errors.append(f"{sid}: cell row/col differ from independent draw pixel indices")
        if cell_from_lonlat(float(r["longitude"]), float(r["latitude"]), grid) != (int(r["cell_row"]), int(r["cell_col"])):
            errors.append(f"{sid}: cell row/col differ from pyproj reprojection of lon/lat")

    temporal = []
    for r in results:
        sid = r["sample_id"]
        for f in FILLED_FIELDS:
            if not r.get(f, "").strip():
                errors.append(f"{sid}: {f} is empty")
        if r["screening_result"] not in RESULT_VALUES:
            errors.append(f"{sid}: screening_result {r['screening_result']!r} not allowed")
        for f in ("ai_class_2020", "ai_class_2025"):
            if r[f] not in CLASSES:
                errors.append(f"{sid}: {f} {r[f]!r} not in legend")
        for year in ("2020", "2025"):
            date = r[f"imagery_{year}_date"]
            if not DATE.match(date):
                errors.append(f"{sid}: imagery_{year}_date {date!r} is not an ISO capture date")
                continue
            if date[:4] != year:
                temporal.append({"sample_id": sid, "target_year": int(year), "capture_date": date,
                                 "issue": "capture year differs from target year; exclude from year-specific conclusions"})
            elif not ("01" <= date[5:7] <= "04"):
                temporal.append({"sample_id": sid, "target_year": int(year), "capture_date": date,
                                 "issue": "capture outside Jan-Apr window"})
            match = SOURCE.match(r[f"source_{year}"])
            if not match:
                errors.append(f"{sid}: source_{year} attribution not in the expected release/provider/sensor/resolution form")
            elif match.group(1) == date:
                errors.append(f"{sid}: capture date equals the Wayback release date; release dates are not capture dates")
    return {
        "status": "pass" if not errors else "fail",
        "inputs": {p.name: (str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p))
                   for p in (SAMPLE, RESULTS, DRAW)},
        "checks": ["30 unique ids and stratum sizes", "ids/order/strata/codes/classes/coordinates equal generated sample",
                   "coordinates/classes/pixel indices equal independent same-seed draw",
                   "cell row/col equal pyproj reprojection on confirmed grid",
                   "all screening fields filled; legend and result vocabularies",
                   "transition code = 10*class_2020 + class_2025 and allowed for its stratum (water keeps 41/42/43)",
                   "ISO capture dates; target-year and Jan-Apr window; capture date not taken from release date",
                   "source attribution names Wayback release id, provider, sensor and resolution"],
        "counts": (counts(results) if Counter(r["stratum"] for r in results) == Counter(STRATA)
                   and all(r["screening_result"] in RESULT_VALUES for r in results) else None),
        "transition_codes_by_stratum": {s: dict(sorted(Counter(r["map_transition_code"] for r in results
                                                                if r["stratum"] == s).items())) for s in STRATA},
        "temporal_flags": temporal, "errors": errors, "warnings": warnings,
        "note": "AI-assisted visual screening record; targeted non-probability sample; not ground truth or accuracy.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="validate without writing; exit 1 on failure")
    args = parser.parse_args()
    report = validate()
    if not args.check:
        OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "counts", "transition_codes_by_stratum",
                                             "temporal_flags", "errors")}, indent=2))
    raise SystemExit(0 if report["status"] == "pass" else 1)


if __name__ == "__main__":
    main()
