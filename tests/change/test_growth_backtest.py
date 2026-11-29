"""Labelled synthetic checks for gross conversion and frozen growth rankings."""

import json
from pathlib import Path
import subprocess
import sys

from affine import Affine
import numpy as np
from pyproj import Transformer
import pytest
import rasterio
import shapely
from shapely.geometry import box, mapping

from analysis.change.grid import fingerprint
from analysis.upgrade.features import period_row
from analysis.upgrade.growth_backtest import read_period_review, target
from analysis.upgrade.release import build_release, read_csv

ROOT = Path(__file__).resolve().parents[2]


def config():
    return json.loads((ROOT / "config/upgrade_growth_backtest.json").read_text())


def test_gross_conversion_uses_common_pixels_and_qa():
    old = np.array([[1, 1, 2, 2], [1, 2, 2, 2]])
    new = np.array([[2, 2, 1, 1], [1, 2, 2, 1]])
    old_valid = np.ones_like(old, dtype=bool)
    new_valid = old_valid.copy()
    new_valid[1, 3] = False
    weights = np.full_like(old, 900.0, dtype=float)
    p = period_row([{"class_id": (old, old_valid)}, {"class_id": (new, new_valid)}],
                   weights, weights.sum(), "lulc_pair")
    evidence = target(p, config())
    assert p["joint_valid_pixels"] == 7
    assert p["new_built_frac"] == pytest.approx(2/7)
    assert p["delta_built_frac"] == 0
    assert evidence["observed_outcome"] == 1 and evidence["observed_sensitivity_outcome"] == 0
    assert target(p, config(), qa_excluded=True)["outcome_unavailable_reason"] == "classification_qa_excluded"
    assert target(p | {"joint_valid_frac": .5}, config())["observed_outcome"] is None
    absent = period_row([{"class_id": (old, old_valid)}, {"class_id": None}], weights, weights.sum(), "lulc_pair")
    assert target(absent, config())["outcome_unavailable_reason"] == "missing_required_band"


def test_real_f01_gate_requires_both_reviewed_periods(tmp_path):
    path = tmp_path / "review.json"
    identity = {"release_id": "study-v1", "grid_id": "study-grid", "is_fixture": False}
    gate = {"period_start": 2015, "period_end": 2020, "status": "validated", "reviewer": "fixture reviewer",
            "evidence": "fixture only", "preapproved_criteria": "fixture rules",
            "independent_class_support": 1, "independent_transition_support": 1, "excluded_cell_ids": ["x"]}
    review = {**identity, "feature": "F01", "input_manifest_sha256": "fixture-sha",
              "validation_status": "validated", "period_gates": [gate]}
    path.write_text(json.dumps(review))
    assert read_period_review(path, identity, "fixture-sha", {"x"}) == (None, None)
    review["period_gates"].append(gate | {"period_start": 2020, "period_end": 2025, "excluded_cell_ids": []})
    path.write_text(json.dumps(review))
    excluded, gates = read_period_review(path, identity, "fixture-sha", {"x"})
    assert excluded == {(2015, 2020): {"x"}, (2020, 2025): set()}
    assert len(gates) == 2
    with pytest.raises(ValueError, match="exact growth input release"):
        read_period_review(path, identity, "wrong", {"x"})


@pytest.fixture
def growth_input(tmp_path):
    width, height = 300, 10
    grid = Affine(30, 0, 776640, 0, -30, 1433340)
    aoi = shapely.segmentize(box(776640, 1433040, 785640, 1433340), 15)
    to_wgs = Transformer.from_crs(32643, 4326, always_xy=True).transform
    sources = {}
    for year in (2015, 2020, 2025):
        values = np.full((height, width), 2, dtype="uint8")
        for i in range(width // 10):
            start = i * 10
            shifted = i % 3 == 0 and year >= 2020
            lo = start + (3 if shifted else 0)
            values[:, lo:lo+3] = 1
            if year == 2025 and i % 3 == 1:
                values[:, start:start+3] = 2
                values[:, start+2:start+4] = 1
                values[:, start+5] = 1
                values[:5, start+2] = 2
                values[:5, start+6] = 1
            if year == 2025 and i == 2:
                values[:, start:start+10] = 0
        path = tmp_path / f"lulc-{year}.tif"
        with rasterio.open(path, "w", driver="GTiff", crs="EPSG:32643", transform=grid,
                           width=width, height=height, count=1, dtype="uint8", nodata=0) as dst:
            dst.write(values, 1)
            dst.set_band_description(1, "class_id")
        sources[str(year)] = {"class_id": {"path": path.name, "is_fixture": True, "grid_id": "fixture-growth",
                                           "version": "fixture-v1", "units": "class code",
                                           "observation_window": [f"{year}-01-01", f"{year}-04-01"]}}
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps({
        "release_id": "fixture-growth-v1", "is_fixture": True, "scope": "fixture",
        "years": [2015, 2020, 2025], "sources": sources,
        "grid": {"source_grid_id": "fixture-growth", "aoi_version": "fixture", "crs": "EPSG:32643",
                 "transform": list(grid)[:6], "height": height, "width": width},
        "aoi_wgs84": mapping(shapely.transform(aoi, to_wgs, interleaved=False)),
    }))
    release = tmp_path / "fixture-release"
    build_release(inputs, release)
    cfg = config()
    cfg.update(block_size_m=900, neighbour_radius_m=120, distance_cap_m=60,
               validation_buffer_m=250, minimum_class_per_fold=1, bootstrap_replicates=0)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg))
    return release, cfg_path


def test_growth_cli_freezes_without_outcomes_and_checks_sensitivity(growth_input, tmp_path):
    release, config_path = growth_input
    packets = tmp_path / "packets"
    outcome = packets / "outcomes"
    sealed = tmp_path / "sealed"
    frozen = tmp_path / "frozen"
    result = tmp_path / "growth"

    def cli(*args):
        return subprocess.run([sys.executable, "-m", "analysis.upgrade", *map(str, args)],
                              cwd=ROOT, check=True, capture_output=True, text=True)

    cli("prepare-growth", "--release", release, "--config", config_path, "--output", packets)
    outcome.rename(sealed)
    cli("freeze-growth", "--training", packets / "training", "--output", frozen)
    manifest = json.loads((frozen / "growth_freeze_manifest.json").read_text())
    assert manifest["trained_methods"] == ["logistic_regression", "random_forest"]
    assert manifest["historical_counts"]["positive"] == 10
    assert manifest["historical_counts"]["negative"] == 20
    assert all(values == [2020] for values in manifest["feature_provenance"]["2020"].values())
    folds = json.loads((frozen / "training_folds.json").read_text())
    assert all(set(fold["training_blocks"]).isdisjoint(fold["validation_blocks"]) for fold in folds["folds"])
    digest = fingerprint(frozen / "frozen_growth_scores.csv")
    sealed.rename(outcome)
    cli("evaluate-growth", "--frozen", frozen, "--outcomes", outcome, "--output", result)
    assert fingerprint(frozen / "frozen_growth_scores.csv") == digest
    details = json.loads((result / "growth_metrics.json").read_text())
    assert details["validation_status"] == "experimental"
    assert details["counts"]["start_eligible"] == 30
    assert details["counts"]["outcome_evaluable"] == 29
    assert details["counts"]["strict_evaluable"] == 6
    full = details["summary_by_cohort"]["full_temporal"]
    assert set(full) == {"existing_built_proximity", "logistic_regression", "random_forest"}
    assert {value["n"] for value in full.values()} == {29}
    assert all(value["positives"] == 10 for value in full.values())
    assert details["outcome_threshold_sensitivity"]["full_temporal"]["random_forest"]["status"] == "no_positive_outcomes"
    rows = {row["cell_id"]: row for row in read_csv(result / "growth_backtest.csv")}
    assert float(rows["r000_c001"]["observed_gross_new_built_frac"]) == pytest.approx(.25, abs=1e-5)
    assert float(rows["r000_c001"]["observed_net_built_change_frac"]) == pytest.approx(0, abs=1e-5)
    missing = rows["r000_c002"]
    assert missing["random_forest"] != "" and missing["observed_outcome"] == ""
    assert float(missing["distance_to_existing_built_m"]) == 60
    assert float(missing["existing_built_proximity"]) == -60
    assert float(missing["built_within_search_radius"]) == 0
    assert float(rows["r000_c000"]["distance_to_existing_built_m"]) == pytest.approx(450**.5, abs=.01)
