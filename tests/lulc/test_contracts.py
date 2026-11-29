"""Regression checks for the versioned Parth LULC input contract."""

import numpy as np
import pandas as pd
import pytest
import json
import csv

from gee.lulc.contracts import (
    YEARS,
    QA_PIXEL_EXCLUDED_BITS,
    QA_RADSAT_USED_BITS,
    QA_RADSAT_INVALID_FLAG_BITS,
    BAND_MAPS,
    SR_SCALE,
    SR_OFFSET,
    mask_qa_numpy,
    mask_used_band_saturation_numpy,
    mask_joint_optical_saturation_numpy,
    sensor_for_year,
    validate_band_names,
    validate_feature_frame,
    load_shared_contract,
    validate_release_identity,
    validate_scene_count,
    window_for_year,
    wilson_interval,
    validate_shared_scene_inventory,
)


def test_cloud_and_cloud_shadow_are_distinct_bits():
    # QA_PIXEL bit 3 is cloud; bit 4 is cloud shadow.
    assert mask_qa_numpy("LC08", np.array([1 << 3], dtype=np.uint16)).tolist() == [False]
    assert mask_qa_numpy("LC08", np.array([1 << 4], dtype=np.uint16)).tolist() == [False]
    assert QA_PIXEL_EXCLUDED_BITS["LC08"] & (1 << 3)
    assert QA_PIXEL_EXCLUDED_BITS["LC08"] & (1 << 4)


@pytest.mark.parametrize("sensor", ["LT05", "LC08", "LC09"])
def test_fill_cloud_dilated_shadow_snow_and_sensor_cirrus_are_masked(sensor):
    bits = [0, 1, 3, 4, 5]
    if sensor in ("LC08", "LC09"):
        bits.append(2)
    for bit in bits:
        assert not mask_qa_numpy(sensor, np.array([1 << bit], dtype=np.uint16))[0]
    if sensor == "LT05":
        assert mask_qa_numpy(sensor, np.array([1 << 2], dtype=np.uint16))[0]


def test_only_saturation_in_used_optical_bands_is_masked_and_water_is_retained():
    # Water is QA_PIXEL bit 7 and must not be confused with cloud/shadow.
    assert mask_qa_numpy("LC08", np.array([1 << 7], dtype=np.uint16), np.array([0]))[0]
    for sensor, bits in QA_RADSAT_USED_BITS.items():
        for bit in bits:
            assert not mask_qa_numpy(sensor, np.array([0]), np.array([1 << bit]))[0]
        for bit in QA_RADSAT_INVALID_FLAG_BITS[sensor]:
            assert not mask_qa_numpy(sensor, np.array([0]), np.array([1 << bit]))[0]
        unused = next(bit for bit in range(16)
                      if bit not in bits and bit not in QA_RADSAT_INVALID_FLAG_BITS[sensor])
        assert mask_qa_numpy(sensor, np.array([0]), np.array([1 << unused]))[0]


def test_partial_band_saturation_preserves_validity_for_other_bands():
    masks = mask_used_band_saturation_numpy("LC08", np.array([1 << 3], dtype=np.uint16))
    assert masks.shape == (1, 6)
    assert masks.tolist() == [[True, True, False, True, True, True]]


def test_shared_joint_optical_mask_rejects_observation_if_any_used_band_saturates():
    for sensor, bits in QA_RADSAT_USED_BITS.items():
        values = np.array([0, 1 << bits[0]], dtype=np.uint16)
        assert mask_joint_optical_saturation_numpy(sensor, values).tolist() == [True, False]


def test_years_use_fixed_sensor_and_january_through_april_window():
    assert [sensor_for_year(y) for y in (2005, 2010, 2015, 2020, 2025)] == [
        ("LT05",), ("LT05",), ("LC08",), ("LC08",), ("LC08", "LC09")
    ]
    assert window_for_year(2020) == ("2020-01-01", "2020-05-01")
    assert window_for_year(2025) == ("2025-01-01", "2025-05-01")


def test_sensor_band_mappings_and_collection_two_scale_are_explicit():
    assert tuple(BAND_MAPS["LT05"].values()) == ("blue", "green", "red", "nir", "swir1", "swir2")
    assert BAND_MAPS["LT05"]["SR_B1"] == "blue"
    assert BAND_MAPS["LT05"]["SR_B7"] == "swir2"
    assert BAND_MAPS["LC08"]["SR_B2"] == "blue"
    assert BAND_MAPS["LC09"]["SR_B7"] == "swir2"
    assert SR_SCALE == 0.0000275
    assert SR_OFFSET == -0.2


def test_missing_band_empty_composite_and_invalid_rows_fail_clearly():
    with pytest.raises(ValueError, match="missing bands"):
        validate_feature_frame(pd.DataFrame({"blue": [0.1]}), expected_rows=1)
    with pytest.raises(ValueError, match="empty composite"):
        validate_feature_frame(pd.DataFrame(columns=["blue", "green", "red", "nir", "swir1", "swir2"]), expected_rows=1)
    frame = pd.DataFrame({name: [0.1] for name in ("blue", "green", "red", "nir", "swir1", "swir2")})
    frame.loc[0, "nir"] = np.nan
    with pytest.raises(ValueError, match="invalid samples"):
        validate_feature_frame(frame, expected_rows=1)
    with pytest.raises(ValueError, match="missing bands"):
        validate_band_names(["blue", "green", "red", "nir", "swir1"])
    with pytest.raises(ValueError, match="empty composite"):
        validate_scene_count(0, "LC08", "2020-01-01", "2020-05-01")
    assert validate_scene_count(2, "LC08", "2020-01-01", "2020-05-01") == 2


def test_zero_valid_support_fails_instead_of_becoming_class_zero():
    frame = pd.DataFrame(columns=["blue", "green", "red", "nir", "swir1", "swir2"])
    with pytest.raises(ValueError, match="zero valid support"):
        validate_feature_frame(frame, expected_rows=0, require_support=True)


def test_new_release_identity_cannot_overwrite_or_mimic_old_release():
    with pytest.raises(ValueError, match="new versioned release"):
        validate_release_identity("aligned_v4", "aligned_v4")
    assert validate_release_identity("lulc_v2", "aligned_v4") == "lulc_v2"


def test_wilson_uncertainty_is_defined_only_with_support():
    low, high = wilson_interval(8, 10)
    assert 0 < low < 0.8 < high < 1
    assert wilson_interval(0, 0) == (None, None)


def test_shared_adapter_keeps_fixed_lulc_window_and_records_producer_release(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "manifests").mkdir()
    grid = {
        "grid_id": "DAYAL_32643_30M_BBOX_V1", "crs": "EPSG:32643",
        "transform": [30, 0, 776640, 0, -30, 1433340],
        "width": 1100, "height": 1120, "aoi_version": "confirmed",
        "season": {"end_exclusive": "2020-04-01"},
    }
    (tmp_path / "config/grid.json").write_text(json.dumps(grid), encoding="utf-8")
    (tmp_path / "manifests/dayal.csv").write_text(
        "product,year,scope,version,status,asset_uri,commit\n"
        "stack,2020,final,v1,ready,projects/example/assets/stack,abc123\n",
        encoding="utf-8",
    )
    contract = load_shared_contract(tmp_path)
    assert contract["window_rule"] == "January 1 inclusive to May 1 exclusive"
    assert contract["source_manifest_release_ids"]["2020"]["version"] == "v1"
    assert contract["producer_season_metadata_available"] is False
    assert contract["repository_window_conflict"] is True
    grid["transform"][2] += 30
    (tmp_path / "config/grid.json").write_text(json.dumps(grid), encoding="utf-8")
    with pytest.raises(ValueError, match="shared grid"):
        load_shared_contract(tmp_path)


def _write_shared_v2_fixture(root):
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "manifests").mkdir(parents=True, exist_ok=True)
    contract_dir = root / "results/prep/shared_contract_v2"
    contract_dir.mkdir(parents=True)
    grid = {
        "grid_id": "DAYAL_32643_30M_BBOX_V1", "crs": "EPSG:32643",
        "transform": [30, 0, 776640, 0, -30, 1433340],
        "width": 1100, "height": 1120, "aoi_version": "confirmed",
        "season": {"annual_start_month_day": "01-01", "annual_end_month_day_exclusive": "05-01"},
    }
    (root / "config/grid.json").write_text(json.dumps(grid), encoding="utf-8")
    contract = {
        **grid, "contract_version": "shared_contract_v2",
        "source_contract": {
            "processing_level": "L2SP",
            "sensor_by_year": {"2005": ["LT05"], "2010": ["LT05"],
                               "2015": ["LC08"], "2020": ["LC08"],
                               "2025": ["LC08", "LC09"]},
        },
        "export_contract": {"release": "shared_contract_v2"},
    }
    (contract_dir / "contract.json").write_text(json.dumps(contract), encoding="utf-8")
    manifest_rows = []
    expected_keys = [(year, "primary") for year in YEARS] + [(2025, "l8_only"), (2025, "l9_only")]
    for year, variant in expected_keys:
        start, end = window_for_year(year)
        asset = f"projects/gis-landcover-bengaluru-515517/assets/final/shared_contract_v2/{variant}/stack_{year}"
        sensors = (("LT05",) if year in (2005, 2010) else
                   ("LC08", "LC09") if year == 2025 and variant == "primary" else
                   ("LC08",) if variant == "l8_only" or year in (2015, 2020) else ("LC09",))
        producer_sensors = {"LT05": "LANDSAT_5", "LC08": "LANDSAT_8", "LC09": "LANDSAT_9"}
        sensor_counts = {producer_sensors[sensor]: 1 for sensor in sensors}
        scene_count = len(sensors)
        manifest_rows.append({
            "product": "stack", "year": str(year), "scope": "final", "variant": variant,
            "version": "shared_contract_v2", "grid_id": grid["grid_id"], "crs": grid["crs"],
            "band_order": "blue,green,red,nir,swir1,swir2,lst_k",
            "asset_uri": asset, "commit": "dayal-commit", "scene_count": str(scene_count),
            "sensor_scene_counts_json": json.dumps(sensor_counts),
            "start_inclusive": start, "end_exclusive": end, "status": "producer_verified",
        })
        folder = "primary" if variant == "primary" else variant
        scene_dir = contract_dir / folder / str(year)
        scene_dir.mkdir(parents=True, exist_ok=True)
        scenes = []
        for sensor_prefix in sensors:
            day = f"{year}-01-08"
            scenes.append({
                "LANDSAT_PRODUCT_ID": f"{sensor_prefix}_L2SP_144051_{year}0108_20250121_02_T1",
                "PROCESSING_LEVEL": "L2SP", "acquisition_utc": f"{day}T05:10:00+00:00",
            })
        (scene_dir / "scenes.json").write_text(json.dumps(scenes), encoding="utf-8")
    columns = list(manifest_rows[0])
    with (root / "manifests/dayal_shared_contract_v2.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(manifest_rows)


def test_shared_adapter_prefers_and_validates_shared_contract_v2(tmp_path):
    _write_shared_v2_fixture(tmp_path)
    shared = load_shared_contract(tmp_path)
    assert shared["shared_contract_status"] == "validated_shared_contract_v2_metadata"
    assert shared["contract_version"] == "shared_contract_v2"
    assert shared["source_manifest_release_ids"]["2025"]["version"] == "shared_contract_v2"
    assert shared["source_manifest_release_ids"]["2025_l8_only"]["asset_uri"].endswith("l8_only/stack_2025")
    assert shared["producer_season_metadata_available"] is True
    assert len(shared["producer_scene_inventory"]["2025"]) == 2


def test_shared_adapter_can_read_versioned_contract_snapshot_outside_checkout(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    producer = tmp_path / "producer_snapshot"
    _write_shared_v2_fixture(producer)
    (repo / "config").mkdir(parents=True)
    (repo / "config/grid.json").write_bytes((producer / "config/grid.json").read_bytes())
    monkeypatch.setenv("GIS_LULC_SHARED_CONTRACT_ROOT", str(producer))
    shared = load_shared_contract(repo)
    assert shared["shared_contract_status"] == "validated_shared_contract_v2_metadata"
    assert shared["source_manifest_release_ids"]["2005"]["contract_version"] == "shared_contract_v2"


def test_shared_scene_inventory_mismatch_fails_closed():
    shared = {
        "shared_contract_status": "validated_shared_contract_v2_metadata",
        "producer_scene_inventory": {"2025": [{"id": "LC08_scene", "date": "2025-01-08"}]},
    }
    provenance = {"scenes": [{"id": "LC08_other", "date": "2025-01-08"}]}
    with pytest.raises(ValueError, match="source scenes differ"):
        validate_shared_scene_inventory(provenance, shared, 2025, ("LC08", "LC09"))
