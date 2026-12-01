import csv
import json
import math

import numpy as np

from gee.lulc import draw_accuracy_sample as draw
from gee.lulc import estimate_accuracy as est


def test_frame_matches_project_eligible_centres():
    rows, cols, lon, lat, grid = draw.eligible_frame()
    assert rows.size == 1_202_707
    assert rows.min() >= 0 and rows.max() < grid["height"] and cols.max() < grid["width"]


def test_committed_sample_is_the_seeded_draw():
    with (draw.OUT / "sample.csv").open(newline="", encoding="utf-8") as stream:
        committed = list(csv.DictReader(stream))
    fresh = draw.draw()
    assert len(committed) == draw.N == 300
    assert len({(r["cell_row"], r["cell_col"]) for r in committed}) == 300
    assert [(int(r["cell_row"]), int(r["cell_col"])) for r in committed] == \
        [(r["cell_row"], r["cell_col"]) for r in fresh]
    design = json.loads((draw.OUT / "design.json").read_text(encoding="utf-8"))
    assert design["seed"] == draw.SEED and design["n"] == 300


def test_sample_contains_no_map_class_columns():
    # Blinding: the interpretation inputs must not carry map labels.
    for name in ("sample.csv", "reference_interpretation.csv"):
        path = draw.OUT / name
        if path.exists():
            header = path.read_text(encoding="utf-8").splitlines()[0].lower()
            assert "lulc" not in header and "map_class" not in header


def test_estimator_hand_example():
    # 10 points: map/ref pairs with 8 agreements.
    pairs = np.array([(1, 1)] * 5 + [(2, 2)] * 3 + [(1, 3), (2, 1)])
    out = est.estimate(pairs, seed=1)
    assert out["n"] == 10 and math.isclose(out["overall_accuracy"], 0.8)
    cm = np.array(out["confusion_counts_map_rows_ref_cols"])
    assert cm[0, 0] == 5 and cm[0, 2] == 1 and cm[1, 0] == 1 and cm.sum() == 10
    expected_se = math.sqrt((1 - 10 / est.FRAME_SIZE) * 0.8 * 0.2 / 9)
    assert math.isclose(out["overall_accuracy_se"], expected_se)
    # Every class row/column here is below MIN_SUPPORT, so no class metric is claimed.
    assert all(v["status"] == "insufficient_support" for v in out["users_accuracy"].values())


def test_estimator_class_metrics_when_supported():
    pairs = np.array([(1, 1)] * 40 + [(1, 2)] * 10 + [(2, 2)] * 30)
    out = est.estimate(pairs, seed=2)
    ua = out["users_accuracy"]["built-up"]
    assert ua["status"] == "estimated" and math.isclose(ua["estimate"], 0.8)
    assert math.isclose(ua["se_binomial"], math.sqrt(0.8 * 0.2 / 49))
    pa = out["producers_accuracy"]["vegetation"]
    assert pa["status"] == "estimated" and math.isclose(pa["estimate"], 30 / 40)
    lo, hi = out["overall_accuracy_ci95_bootstrap"]
    assert lo < out["overall_accuracy"] < hi


def test_upper_bound_from_marginals():
    comp = {"classes": {"built-up": {"proportion": 0.2}, "vegetation": {"proportion": 0.3},
                        "agriculture/barren": {"proportion": 0.45}, "water": {"proportion": 0.05}}}
    mapf = {"built-up": 0.85, "vegetation": 0.14, "agriculture/barren": 0.0, "water": 0.01}
    assert math.isclose(est.oa_upper_bound(mapf, comp)["point"], 0.2 + 0.14 + 0.0 + 0.01)


def test_committed_interpretation_is_complete_and_in_window():
    with (draw.OUT / "reference_interpretation.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 600
    assert {(r["ref_id"], r["year"]) for r in rows} == {(f"R{i:03d}", y) for i in range(1, 301) for y in ("2020", "2025")}
    for r in rows:
        assert r["capture_date"][:4] == r["year"] and "01" <= r["capture_date"][5:7] <= "04"
        assert r["capture_date"] != r["wayback_release_date"]
        assert r["ref_class"] in est.NAME_TO_CODE and r["confidence"] in {"high", "medium", "low"}
