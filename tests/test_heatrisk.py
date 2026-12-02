"""Tests for the heat-risk extension (heatrisk/)."""
from __future__ import annotations

import csv
import json

import numpy as np
import pytest

from heatrisk import YEARS, cooling, exposure, hotspots, metro, priority, vertical
from heatrisk.data import CELL_M, ORIGIN_X, ORIGIN_Y, ROOT, load_cells, load_thermal
from heatrisk.metrics import ols, relative

OUT = ROOT / "results/heatrisk/v1"


@pytest.fixture(scope="module")
def base():
    cells = load_cells()
    return cells, relative(load_thermal(cells))


def test_lattice_matches_grid_contract(base):
    cells, _ = base
    assert len(cells) == 12211
    # every clipped cell polygon lies inside its 300 m lattice square
    minx = ORIGIN_X + cells.col * CELL_M
    maxy = ORIGIN_Y - cells.row * CELL_M
    assert np.all(cells.bounds[:, 0] >= minx - 1e-6) and np.all(cells.bounds[:, 2] <= minx + CELL_M + 1e-6)
    assert np.all(cells.bounds[:, 3] <= maxy + 1e-6) and np.all(cells.bounds[:, 1] >= maxy - CELL_M - 1e-6)


def test_relative_lst_is_centred_per_year(base):
    _, rel = base
    for y in YEARS:
        assert np.nanmedian(rel[f"rel_lst_{y}"]) == pytest.approx(0, abs=1e-9)


def test_ols_recovers_known_slope():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(500, 2))
    y = 1 + 2 * x[:, 0] - 3 * x[:, 1] + rng.normal(scale=0.01, size=500)
    m = ols(y, x, ["a", "b"])
    assert m["coef"]["a"] == pytest.approx(2, abs=0.01) and m["coef"]["b"] == pytest.approx(-3, abs=0.01)


def test_auc_bounds():
    s = np.array([0.1, 0.2, 0.8, 0.9])
    assert hotspots.auc(s, np.array([0, 0, 1, 1])) == 1.0
    assert hotspots.auc(s, np.array([1, 1, 0, 0])) == 0.0


def test_cooling_profile_detects_synthetic_lake(base):
    cells, rel = base
    fake = {k: v.copy() for k, v in rel.items()}
    i0 = len(cells) // 2
    d = np.hypot(cells.x - cells.x[i0], cells.y - cells.y[i0])
    fake["rel_lst_2025"] = np.minimum(d / 1000.0, 1.5) - 1.5      # cooler near the source, flat beyond 1.5 km
    src = np.zeros(len(cells), bool)
    src[i0] = True
    p = cooling.profile(cells, fake, src, 2025)
    assert p["bands"][0]["mean_rel_lst"] < p["far_field_mean_rel_lst_2100_3300m"]
    assert 1200 <= p["reach_m_within_0p25c_of_far_field"] <= 1500


def test_metro_assignment_and_matching(base):
    cells, rel = base
    st = metro.load_stations(ROOT / "data/heatrisk/metro_stations.csv")
    assert sum("yellow" in s["lines"] for s in st) == 16
    a = metro.assign(cells, st)
    assert not np.any(a["treated"] & a["control"])
    assert a["dist_yellow_m"][a["treated"]].max() <= metro.TREAT_M
    tr, m = metro._match(rel, a)
    assert m.shape == (len(tr), metro.K) and np.all(a["control"][m])
    # matching balances the 2015 baseline
    assert abs(np.nanmean(rel["rel_lst_2015"][tr]) - np.nanmean(rel["rel_lst_2015"][m])) < 0.2


def test_facility_counts_land_in_the_right_cell(base, tmp_path):
    cells, _ = base
    from pyproj import Transformer
    i = 100
    lon, lat = Transformer.from_crs(32643, 4326, always_xy=True).transform(cells.x[i], cells.y[i])
    p = tmp_path / "f.csv"
    p.write_text(f"osm_id,amenity,group,name,lat,lon\nn1,school,school,X,{lat},{lon}\n", encoding="utf-8")
    c = exposure.facility_counts(cells, p)
    assert c["school"][i] == 1 and c["school"].sum() == 1


def test_priority_only_ranks_settled_eligible_cells(base):
    cells, rel = base
    fac = {g: np.zeros(len(cells), int) for g in exposure.GROUPS}
    fac["school"][:50] = 1
    hs = {"hot_years": np.zeros(len(cells))}
    pr = priority.run(rel, hs, fac, None)
    ranked = pr["rank"] >= 1
    assert ranked.sum() == pr["eligible_cells"]
    assert np.all(priority.settled(rel, fac, None)[ranked])
    assert np.all(rel["ndvi_2025"][ranked] < priority.TARGET_NDVI)
    assert np.all(pr["indicative_cooling_c"][ranked] >= 0)


def test_vertical_reports_not_run_without_export(base):
    _, rel = base
    assert vertical.run(rel, None)["status"] == "not_run_needs_open_buildings_export"


def test_vertical_runs_with_synthetic_export(base):
    _, rel = base
    n = len(rel["rel_lst_2025"])
    rng = np.random.default_rng(1)
    b = {"bldg_presence_2023": rng.uniform(0, 1, n), "bldg_height_m_2023": rng.uniform(3, 30, n),
         "bldg_presence_2016": rng.uniform(0, 1, n), "bldg_height_m_2016": rng.uniform(3, 30, n)}
    b["bldg_height_m_2023"][:10] = np.nan
    out = vertical.run(rel, b)
    assert out["status"] == "run" and "height_m" in out["rel_lst_2025"]["model_B"]["coef"]
    model = out["rel_lst_2025"]
    assert model["model_A"]["n"] == model["model_B"]["n"] == n - 10
    assert model["r2_gain"] >= 0


def test_committed_outputs_are_consistent():
    s = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    with (OUT / "cells_heatrisk.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == s["cells"] == 12211
    for y in YEARS:
        assert sum(r[f"hot_{y}"] == "1" for r in rows) == s["hotspots"]["hot_cells_by_year"][str(y)]
    assert sum(r["persistent"] == "1" for r in rows) == s["hotspots"]["persistent_cells"]
    ranks = sorted(int(r["priority_rank"]) for r in rows if int(r["priority_rank"]) > 0)
    assert ranks == list(range(1, len(ranks) + 1))
    assert "not the issue #9 rerun" in s["hotspots"]["note"]
    assert any("precedes the Yellow Line opening" in c for c in s["caveats"])


def test_web_payload_matches_results():
    w = json.loads((ROOT / "web/data/cells.json").read_text(encoding="utf-8"))
    assert w["n"] == 12211 and len(w["columns"]["cell_id"]) == 12211
    assert len(w["node_lon"]) == max(w["columns"]["row"]) + 2
    assert len(w["node_lon"][0]) == max(w["columns"]["col"]) + 2
    lon, lat = np.array(w["node_lon"]), np.array(w["node_lat"])
    assert 77.5 < lon.min() < lon.max() < 77.9 and 12.6 < lat.min() < lat.max() < 13.0


def test_priority_rank_is_stable_under_tiny_numeric_noise(base):
    cells, rel = base
    fac = {g: np.zeros(len(cells), int) for g in exposure.GROUPS}
    fac["bus_stop"][::7] = 1
    hs = {"hot_years": np.zeros(len(cells))}
    a = priority.run(rel, hs, fac, None)["rank"]
    noisy = {k: (v + 1e-13 if k.startswith("rel_lst") else v) for k, v in rel.items()}
    b = priority.run(noisy, hs, fac, None)["rank"]
    assert np.array_equal(a, b)
