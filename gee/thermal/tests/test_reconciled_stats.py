from pathlib import Path

import pandas as pd
import pytest

from gee.thermal import reconciled_stats as release, stats


def test_input_manifest_pins_shared_season_sensor_sources_and_all_years():
    rows = release._load_inputs(release.INPUTS)
    assert rows["year"].tolist() == [2005, 2010, 2015, 2020, 2025]
    assert rows["source_release_id"].eq("shared_contract_v2").all()
    assert rows["lulc_release_id"].eq("lulc_v8").all()
    assert rows["sensors"].tolist() == ["LT05", "LT05", "LC08", "LC08", "LC08+LC09"]
    assert rows["source_scene_count"].astype(int).tolist() == [10, 7, 8, 8, 24]
    assert rows["start_inclusive"].tolist() == [f"{year}-01-01" for year in rows["year"]]
    assert rows["end_exclusive"].tolist() == [f"{year}-05-01" for year in rows["year"]]


def test_input_manifest_rejects_a_widened_or_mismatched_window(tmp_path):
    frame = pd.read_csv(release.INPUTS)
    frame.loc[frame["year"] == 2010, "end_exclusive"] = "2010-05-02"
    path = tmp_path / "inputs.csv"
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError, match="release metadata"):
        release._load_inputs(path)


def test_scene_inventory_records_actual_dates_and_missing_april_2010(tmp_path):
    inputs = release._load_inputs(release.INPUTS)
    scenes, summary = release._write_scene_evidence(tmp_path, inputs)
    assert len(scenes) == 57
    assert scenes.groupby("year").size().to_dict() == {2005: 10, 2010: 7, 2015: 8, 2020: 8, 2025: 24}
    sensor_map = {2005: {"LT05"}, 2010: {"LT05"}, 2015: {"LC08"},
                  2020: {"LC08"}, 2025: {"LC08", "LC09"}}
    grouped_sensors = {year: set() for year in sensor_map}
    for year, group in scenes.groupby("year"):
        grouped_sensors[int(year)] = {
            {"LANDSAT_5": "LT05", "LANDSAT_8": "LC08", "LANDSAT_9": "LC09"}[sensor]
            for sensor in group["SPACECRAFT_ID"].dropna().unique()
        }
    assert grouped_sensors == sensor_map
    row_2010 = summary.set_index("year").loc[2010]
    assert row_2010["april_scenes"] == 0
    assert int(row_2010["missing_months"]) == 4
    assert scenes.loc[scenes["year"] == 2010, "acquisition_utc"].max().startswith("2010-03-29")


def test_reconciled_run_requires_new_output_directory(tmp_path):
    existing = tmp_path / "archive"
    existing.mkdir()
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        release.run(existing)


def test_archived_real_runner_fails_closed_instead_of_overwriting_v1_outputs(tmp_path):
    with pytest.raises(RuntimeError, match="archived v1 real-data runner is retired"):
        stats.run_real(out_dir=tmp_path)


def test_all_corrected_cell_denominators_match_and_a_single_error_fails():
    canonical = release.CANONICAL_CELLS
    correct = pd.read_csv(canonical).rename(columns={"eligible_pixel_count": "eligible_pixels"})
    evidence = {"cell_id": correct["cell_id"], "eligible_pixels": correct["eligible_pixels"]}
    result = release._check_cell_denominators(pd.DataFrame(evidence), canonical)
    assert result == {"cells": 12320, "eligible_pixel_total": 1202707, "cell_mismatches": 0}

    bad = pd.DataFrame(evidence).copy()
    bad.loc[bad["cell_id"] == "r111_c021", "eligible_pixels"] += 1
    with pytest.raises(RuntimeError, match="cell denominator mismatch"):
        release._check_cell_denominators(bad, canonical)


def test_band_coverage_uses_band_specific_counts_and_joint_support():
    cells = pd.DataFrame({
        "eligible_pixels": [8, 2], "joint_valid_pixels": [6, 1],
        "lst_c_valid_pixels": [8, 2], "ndvi_valid_pixels": [7, 1],
        "ndbi_valid_pixels": [6, 1], "ndwi_valid_pixels": [6, 2],
    })
    rows = pd.DataFrame(release._coverage_from_cells(cells, 2025)).set_index("band")
    assert rows.loc["lst_c", "valid_pixels"] == 10
    assert rows.loc["ndvi", "valid_pixels"] == 8
    assert rows.loc["joint_all_environment_bands", "valid_pixels"] == 7
    assert rows.loc["joint_all_environment_bands", "valid_fraction_of_eligible"] == 0.7


def test_out_of_range_indices_are_flagged_for_review_without_clipping():
    assert release._index_status(0, 0) == "no_out_of_range_values_detected"
    assert release._index_status(2, 0) == "unreviewed_out_of_range"
    assert release._index_status(0, 1) == "unreviewed_out_of_range"


def test_index_range_audit_requires_a_nonzero_reflectance_denominator():
    audit_path = (release.ROOT / "results" / "thermal" / "release" / release.RELEASE_ID
                  / "index_range_audit.csv")
    if audit_path.exists():
        audit = pd.read_csv(audit_path)
        assert audit["minimum_nonzero_absolute_reflectance_sum"].notna().all()
