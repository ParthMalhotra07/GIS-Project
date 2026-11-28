"""Labelled synthetic tests for the F09 training/outcome boundary."""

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
from analysis.upgrade.heat_backtest import evaluate_heat, freeze_heat, prepare_heat
from analysis.upgrade.prediction import blocked_folds, check_spatial_split, ranking_metrics, validate_cutoff
from analysis.upgrade.release import build_release, read_csv

ROOT = Path(__file__).resolve().parents[2]
YEARS = (2005, 2010, 2015, 2020, 2025)


@pytest.fixture
def heat_input(tmp_path):
    width, height = 300, 10
    count = width // 10
    years = {}
    gis = Affine(30, 0, 776640, 0, -30, 1433340)
    aoi = shapely.segmentize(box(776640, 1433040, 785640, 1433340), 15)
    wgs = Transformer.from_crs(32643, 4326, always_xy=True).transform
    output = tmp_path / "fixture-release"
    hotspot_csv = tmp_path / "annual_cells.csv"
    lines = ["year,cell_id,hot,z,p_upper,inference_status"]
    source_hashes = {}
    for year in YEARS:
        path = tmp_path / f"lst-{year}.tif"
        temps = np.tile(np.repeat(20.0 + np.arange(count)/10 + (year-2005)/5, 10), (height, 1)).astype("float32")
        if year == 2025:
            temps[:, 20:30] = -9999
        with rasterio.open(path, "w", driver="GTiff", crs="EPSG:32643", transform=gis,
                           width=width, height=height, count=1, dtype="float32", nodata=-9999) as dst:
            dst.write(temps, 1)
            dst.set_band_description(1, "lst_c")
        years[str(year)] = {"lst_c": {"path": path.name, "is_fixture": True, "grid_id": "fixture-heat",
                                     "version": "fixture-v1", "observation_window": [f"{year}-01-01", f"{year}-04-01"],
                                     "units": "degC"}}
        source_hashes[str(year)] = {"sha256": fingerprint(path)}
        for i in range(count):
            flag = (i % 3 == (1 if year == 2025 else 0)) if year != 2015 else False
            lines.append(f"{year},r000_c{i:03d},{flag},{(i % 6 - 2)/2},0.01,tested")
    hotspot_csv.write_text("\n".join(lines) + "\n")
    run = tmp_path / "run.json"
    run.write_text(json.dumps({"grid_id": "fixture-heat_300M_V1", "is_fixture": True,
                               "output_sha256": {"annual_cells.csv": fingerprint(hotspot_csv)},
                               "input_references": source_hashes, "run_id": "fixture-hotspots",
                               "significance": {"B": 999}}))
    src = tmp_path / "fixture-heat.json"
    src.write_text(json.dumps({
        "release_id": "fixture-heat-v1", "is_fixture": True, "scope": "fixture",
        "years": list(YEARS), "sources": years,
        "grid": {"source_grid_id": "fixture-heat", "aoi_version": "fixture", "crs": "EPSG:32643",
                 "transform": list(gis)[:6], "height": height, "width": width},
        "aoi_wgs84": mapping(shapely.transform(aoi, wgs, interleaved=False)),
        "hotspots": {"path": hotspot_csv.name, "run_path": run.name, "run_sha256": fingerprint(run)},
    }))
    build_release(src, output)
    config = json.loads((ROOT / "config/upgrade_heat_backtest.json").read_text())
    config.update(block_size_m=900, neighbour_radius_m=120, validation_buffer_m=250,
                  minimum_class_per_fold=1, bootstrap_replicates=0)
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(config))
    return output, cfg


def test_temporal_and_spatial_leakage_guards():
    with pytest.raises(ValueError, match="Future"):
        validate_cutoff({"neighbor_lst": [2025]}, 2020)
    points = np.array([[0, 0], [600, 0], [1000, 0]])
    with pytest.raises(ValueError, match="group leakage"):
        check_spatial_split(np.array([0]), np.array([1]), np.array(["same", "same", "west"]), points, 0)
    with pytest.raises(ValueError, match="breach"):
        check_spatial_split(np.array([1]), np.array([2]), np.array(["same", "same", "west"]), points, 410)


def test_ranks_ties_ap_and_missing_positives():
    rows = [{"cell_id": name, "score": score, "observed_outcome": label}
            for name, score, label in (("b", 3, 0), ("a", 3, 1), ("c", 2, 1), ("d", 1, 0))]
    metrics = ranking_metrics(rows, "score")
    assert metrics["average_precision"] == pytest.approx((.5 + 2/3)/2)
    assert metrics["top_decile_capture"] == .5 and metrics["precision_at_top_decile"] == 1
    assert ranking_metrics([], "score")["status"] == "empty_cohort"
    for row in rows:
        row["observed_outcome"] = 0
    zero = ranking_metrics(rows, "score")
    assert zero["average_precision"] is None and zero["status"] == "no_positive_outcomes"
    folds, reason = blocked_folds(np.array([[0, 0], [1000, 0], [3000, 0]]),
                                 np.array(["a", "b", "c"]), np.array([0, 0, 0]),
                                 {"cv_folds": 3, "validation_buffer_m": 10, "minimum_class_per_fold": 1})
    assert len(folds) == 3 and reason == "insufficient_classes_after_spatial_buffer"


def test_full_cli_freezes_scores_and_evaluates_2025_later(heat_input, tmp_path):
    release, config = heat_input

    def cli(*args):
        return subprocess.run([sys.executable, "-m", "analysis.upgrade", *map(str, args)],
                              cwd=ROOT, check=True, capture_output=True, text=True)

    packets, frozen, output = [tmp_path / part for part in ("packets", "frozen", "heat-backtest")]
    cli("prepare-heat", "--release", release, "--config", config, "--output", packets)
    outcomes = packets / "outcomes"
    held = tmp_path / "sealed-2025"
    outcomes.rename(held)
    cli("freeze-heat", "--training", packets / "training", "--output", frozen)
    fm = json.loads((frozen / "heat_freeze_manifest.json").read_text())
    assert fm["trained_methods"] == ["logistic_regression", "random_forest"]
    holdout = json.loads((frozen / "training_folds.json").read_text())
    assert holdout["held_out_blocks"]
    fit_cells = set(holdout["training_cells_used"])
    training = read_csv(packets / "training" / "historical_training.csv")
    assert all(row["spatial_block"] not in holdout["held_out_blocks"]
               for row in training if row["cell_id"] in fit_cells)
    for fold in holdout["folds"]:
        assert set(fold["training_blocks"]).isdisjoint(fold["validation_blocks"])
    freeze_hash = fingerprint(frozen / "frozen_heat_scores.csv")

    held.rename(outcomes)
    cli("evaluate-heat", "--frozen", frozen, "--outcomes", outcomes, "--output", output)
    result = json.loads((output / "heat_metrics.json").read_text())
    assert fingerprint(frozen / "frozen_heat_scores.csv") == freeze_hash
    assert result["model_status"] == "fitted"
    assert result["validation_status"] == "experimental"
    assert result["counts"]["start_eligible"] == 20
    assert result["counts"]["outcome_evaluable"] == 19
    assert 0 < result["counts"]["strict_evaluable"] < 19
    assert result["later_outcome_exclusion_counts"] == {"insufficient_target_thermal_coverage": 1}
    full = result["summary_by_cohort"]["full_temporal"]
    assert set(full) == {"starting_lst", "starting_gi_z", "logistic_regression", "random_forest"}
    assert {value["n"] for value in full.values()} == {19}
    rows = {row["cell_id"]: row for row in read_csv(output / "heat_backtest.csv")}
    missing = rows["r000_c002"]
    assert missing["start_eligible"] == "True"
    assert missing["outcome_evaluable"] == "False" and missing["observed_outcome"] == ""
    assert missing["random_forest_rank"] == "" and missing["random_forest"] != ""

    manifest = outcomes / "packet_manifest.json"
    metadata = json.loads(manifest.read_text())
    metadata["release_id"] = "fixture-wrong"
    manifest.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="differs from the frozen release"):
        evaluate_heat(frozen, outcomes, tmp_path / "wrong-release")


def test_freeze_rejects_future_provenance(heat_input, tmp_path):
    release, config = heat_input
    packets = tmp_path / "packets"
    prepare_heat(release, config, packets)
    path = packets / "training" / "packet_manifest.json"
    manifest = json.loads(path.read_text())
    manifest["feature_provenance"]["2020"]["start_lst_c"] = [2025]
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Future"):
        freeze_heat(packets / "training", tmp_path / "leaking-freeze")


def test_each_model_fits_only_its_fold_then_refits_on_training(monkeypatch):
    import analysis.upgrade.backtest as heat

    calls = []

    class Estimator:
        def fit(self, x, y):
            calls.append(x[:, 0].tolist())
            return self

        def predict_proba(self, x):
            return np.full((len(x), 2), .5)

    monkeypatch.setattr(heat, "estimators", lambda seed: {"fixture": [("one", Estimator())]})
    data = np.array([[0.0], [1.0], [100.0], [101.0]])
    labels = np.array([0, 1, 0, 1])
    folds = [(np.array([0, 1]), np.array([2, 3]), [[1, 1], [1, 1]]),
             (np.array([2, 3]), np.array([0, 1]), [[1, 1], [1, 1]])]
    _, tuning = heat.train_models(data, labels, folds, 42)
    assert calls == [[0, 1], [100, 101], [0, 1, 100, 101]]
    assert tuning["fixture"]["chosen"] == "one"
