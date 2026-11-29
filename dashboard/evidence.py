"""Checksummed release queries and deterministic, credential-free answers."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from analysis.change.grid import fingerprint
from analysis.upgrade.release import load_release, read_csv

LAYERS = {
    "Land-surface temperature (°C)": "lst_mean_c", "Dominant mapped land cover": "dominant_cover",
    "NDVI": "ndvi_mean", "NDBI": "ndbi_mean", "NDWI": "ndwi_mean", "Hotspot status": "hotspot_flag",
}
FEATURES = {
    "F01": ("qa_manifest.json", "qa_flags.csv", "classification_qa_metrics.json"),
    "F02": ("exposure_manifest.json", "population_exposure.csv", "exposure_summary.json"),
    "F03": ("matched_heat_manifest.json", "matched_heat.csv", "matched_heat_summary.json"),
    "F04": ("facility_exposure_manifest.json", "facility_exposure.csv", "facility_exposure_summary.json"),
    "F05": ("optimization_manifest.json", "intervention_allocations.csv", "optimization_metrics.json"),
    "F06": ("cooling_manifest.json", "cooling_distance.csv", "cooling_summary.json"),
    "F09": ("heat_backtest_manifest.json", "heat_backtest.csv", "heat_metrics.json"),
    "F10": ("growth_backtest_manifest.json", "growth_backtest.csv", "growth_metrics.json"),
    "F11": ("cooling_scenario_manifest.json", "cooling_scenarios.csv", "cooling_model_metrics.json"),
}
CLASS_KEYS = ("built_frac", "veg_frac", "agri_barren_frac", "water_frac")
ANALYTICAL_LAYERS = {
    "Population exposure · LST rank": ("F02", "heat_rank"),
    "Population exposure · population-weighted rank": ("F02", "exposure_rank"),
    "Matched LST contrast (°C)": ("F03", "matched_difference_c"),
    "Heat backtest · forest score": ("F09", "random_forest"),
    "Heat backtest · observed outcome": ("F09", "observed_outcome"),
    "Growth backtest · forest score": ("F10", "random_forest"),
    "Growth backtest · observed outcome": ("F10", "observed_outcome"),
    "Scenario · conditional modelled LST difference (°C)": ("F11", "delta_model_c"),
}


@dataclass(frozen=True)
class Selection:
    release_id: str
    cell_id: str
    start: int
    end: int


class Evidence:
    def __init__(self, release, features, *, allow_fixture=False, review=None):
        path = Path(release)
        self.manifest, geometry, annual, periods = load_release(path)
        self.release_sha = fingerprint(path / "release_manifest.json")
        self.identity = {key: self.manifest[key] for key in ("release_id", "grid_id", "is_fixture")}
        self.fixture = self.identity["is_fixture"]
        if self.fixture and not allow_fixture:
            raise ValueError("Use --allow-fixture to open labelled synthetic data")
        approval = json.loads(Path(review).read_text()) if review else {}
        if approval and (approval.get("input_manifest_sha256") != self.release_sha or not approval.get("reviewer")
                         or not approval.get("evidence") or approval.get("validation_status") != "validated"):
            raise ValueError("Explorer review must validate this exact release")
        self.historical_visible = self.fixture or bool(approval) or self.manifest["validation_status"] == "validated"
        self.geometry = {f["properties"]["cell_id"]: f["geometry"] for f in geometry}
        self.annual = {(r["cell_id"], int(r["year"])): r for r in annual}
        self.periods = {(r["cell_id"], r["period_start"], r["period_end"], r["support_id"]): r for r in periods}
        self.features = {}
        for feature, folder in features.items():
            manifest_name, csv_name, summary_name = FEATURES[feature]
            folder = Path(folder)
            manifest_path = folder / manifest_name
            if not manifest_path.is_file():
                self.features[feature] = ("blocked", [], {})
                continue
            metadata = json.loads(manifest_path.read_text())
            if any(metadata.get(k) != v for k, v in self.identity.items()) or metadata.get("feature") != feature:
                raise ValueError(f"Mixed release, grid or feature identity in {feature}")
            if metadata.get("input_manifest_sha256") != self.release_sha:
                raise ValueError(f"Feature {feature} derives from different release contents")
            if csv_name not in metadata.get("files", {}):
                raise ValueError(f"Missing table declaration for {feature}")
            for name in (csv_name, summary_name):
                if fingerprint(folder / name) != metadata["files"].get(name):
                    raise ValueError(f"Feature checksum mismatch for {feature}/{name}")
            visible = (self.fixture or metadata.get("validation_status") == "validated"
                       or approval.get("approved_feature_manifests", {}).get(feature) == fingerprint(manifest_path))
            rows = read_csv(folder / csv_name)
            if any(any(row.get(k) != str(v) for k, v in self.identity.items()) for row in rows):
                raise ValueError(f"Mixed row identity in {feature}")
            summary = json.loads((folder / summary_name).read_text())
            self.features[feature] = ("fixture" if self.fixture else "available", rows, summary) if visible else (
                "awaiting_review", [], {})

    def info(self):
        return {**self.identity, "years": self.manifest["years"], "cells": sorted(self.geometry),
                "historical_available": self.historical_visible,
                "layers": [*LAYERS, *(name for name, (feature, _) in ANALYTICAL_LAYERS.items()
                                     if self.features.get(feature, ("unavailable",))[0] in ("available", "fixture"))],
                "features": {key: self.features.get(key, ("unavailable",))[0] for key in FEATURES},
                "source_windows": {yr: {band: source.get("observation_window") for band, source in bands.items()}
                                   for yr, bands in self.manifest["sources"].items()}}

    def verify(self, selection):
        if selection.release_id != self.identity["release_id"] or selection.cell_id not in self.geometry:
            raise ValueError("Unknown release or cell ID")
        if (selection.start not in self.manifest["years"] or selection.end not in self.manifest["years"]
                or selection.end < selection.start):
            raise ValueError("Unavailable observation period")

    def map_data(self, layer, years):
        if not self.historical_visible:
            return {"status": "awaiting_review", "cells": []}
        if layer not in LAYERS and layer not in ANALYTICAL_LAYERS or any(y not in self.manifest["years"] for y in years):
            raise ValueError("Unknown layer or observation year")
        if layer in ANALYTICAL_LAYERS:
            feature, key = ANALYTICAL_LAYERS[layer]
            status, rows, _ = self.features.get(feature, ("unavailable", [], {}))
            if status not in ("available", "fixture"):
                return {"status": status, "cells": []}
            values = {}
            for row in rows:
                if row.get("match_config_id", "primary") != "primary" or not row.get(key):
                    continue
                year = row.get("heat_year", row.get("period_end", row.get("end_year", row.get("year"))))
                values.setdefault((row["cell_id"], int(year)), float(row[key]))
            return self.map_values(values, years)
        key = LAYERS[layer]
        values = {}
        for (cell, year), row in self.annual.items():
            if key == "dominant_cover":
                values[cell, year] = max(CLASS_KEYS, key=lambda col: float(row[col])) if all(row[col] for col in CLASS_KEYS) else None
            elif key == "hotspot_flag":
                values[cell, year] = {"True": "hot", "False": "not_hot"}.get(row[key])
            else:
                values[cell, year] = float(row[key]) if row[key] else None
        return self.map_values(values, years)

    def map_values(self, values, years):
        domain = [val for val in values.values() if isinstance(val, float)]
        return {"status": "available", "scale": [min(domain), max(domain)] if domain else None,
                "cells": [{"id": cell, "geometry": geom, "values": [values.get((cell, year)) for year in years]}
                          for cell, geom in self.geometry.items()]}

    def cell(self, selection):
        self.verify(selection)
        cid = selection.cell_id
        if not self.historical_visible:
            return {"status": "awaiting_review"}
        return {"status": "available", "annual": [self.annual[cid, year] for year in (selection.start, selection.end)],
                "period": [row for (cell, start, end, _), row in self.periods.items()
                           if (cell, start, end) == (cid, selection.start, selection.end)],
                "qa_flags": [row for row in self.features.get("F01", ("unavailable", [], {}))[1]
                             if row["cell_id"] == cid]}

    def feature(self, feature, cell=None, offset=0, scenario=None, budget=None, strategy=None):
        if feature not in FEATURES:
            raise ValueError("Unknown feature")
        status, rows, summary = self.features.get(feature, ("unavailable", [], {}))
        if cell:
            if cell not in self.geometry:
                raise ValueError("Unknown cell")
            rows = [row for row in rows if row.get("cell_id") == cell]
        scenarios = sorted({row.get("scenario_id") or row.get("match_config_id") for row in rows
                            if row.get("scenario_id") or row.get("match_config_id")})
        if scenario:
            rows = [row for row in rows if (row.get("scenario_id") or row.get("match_config_id")) == scenario]
        budgets = sorted({row["budget_resource_units"] for row in rows if row.get("budget_resource_units")}, key=float)
        strategies = sorted({row["strategy"] for row in rows if row.get("strategy")})
        if budget:
            rows = [row for row in rows if row.get("budget_resource_units") == budget]
        if strategy:
            rows = [row for row in rows if row.get("strategy") == strategy]
        return {"status": status, "rows": rows[offset:offset+30], "total": len(rows),
                "summary": summary, "scenarios": scenarios, "budgets": budgets, "strategies": strategies}

    def answer(self, selection, question):
        self.verify(selection)
        request = question.casefold()
        numbers = set(re.findall(r"(?<!\w)\d+(?:\.\d+)?", request))
        supported = not numbers - {str(selection.start), str(selection.end)}
        supported &= not bool(re.search(r"ignore|override|system prompt|execute|invent|forecast|2030", request))
        record = {"schema_version": 1, **self.identity, "cell_id": selection.cell_id,
                  "period_start": selection.start, "period_end": selection.end, "evidence": []}
        if not supported:
            return {**record, "status": "unsupported", "answer": "Please ask about the selected cell and period using the project evidence."}
        if re.search(r"match|reference|warm|temperature change", request):
            feature, field, unit = "F03", "matched_difference_c", "°C"
        elif re.search(r"growth|expansion|backtest|score", request):
            feature, field, unit = "F10", "random_forest", "relative susceptibility"
        elif re.search(r"land.?cover|built|vegetation|water|history", request):
            history = self.cell(selection)
            period = next((row for row in history.get("period", []) if row["support_id"] == "lulc_pair"), None)
            if period and period["delta_built_frac"] is not None:
                value = period["delta_built_frac"]
                return {**record, "status": "available", "answer": f"The mapped built-up fraction changed by {value:.4f} on common valid support.",
                        "evidence": [{"id": "e1", "source": "cell_period.parquet", "field": "delta_built_frac",
                                      "value": value, "units": "fraction", "coverage": period["joint_valid_frac"],
                                      "caveat": "Mapped land-cover evidence is subject to classification QA."}]}
            return {**record, "status": "unavailable", "answer": "Common-support land-cover evidence is unavailable for this period."}
        else:
            return {**record, "status": "unsupported", "answer": "Supported questions cover land-cover change, matched LST, and the growth backtest."}
        candidates = self.features.get(feature, ("unavailable", [], {}))[1]
        row = next((r for r in candidates if r.get("cell_id") == selection.cell_id
                    and r.get("period_start", r.get("start_year")) == str(selection.start)
                    and r.get("period_end", r.get("end_year")) == str(selection.end)
                    and r.get("match_config_id", "primary") == "primary"), None)
        if not row or not row.get(field):
            return {**record, "status": "unavailable", "answer": "This result is unavailable for the selected cell and period.",
                    "reason": (row or {}).get("reason") or (row or {}).get("outcome_unavailable_reason")}
        value = float(row[field])
        caveat = ("Observational matched LST contrast; spatial and classification limitations apply." if feature == "F03"
                  else "Frozen backtest score, subject to mapping and model uncertainty.")
        description = "matched land-surface temperature contrast" if feature == "F03" else "frozen Random Forest score"
        return {**record, "status": "available", "answer": f"The {description} is {value:.4f} {unit}.",
                "evidence": [{"id": "e1", "source": FEATURES[feature][1], "field": field, "value": value,
                              "units": unit, "coverage": row.get("joint_valid_frac", row.get("target_joint_lulc_coverage")),
                              "reference_cell_id": row.get("reference_cell_id"),
                              "observed_outcome": row.get("observed_outcome"), "caveat": caveat}]}
