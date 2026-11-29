"""Shared input and validation rules for Parth's versioned LULC pipeline.

The producer contract owns the grid. This adapter checks that grid and reads
available producer release IDs while applying the agreed LULC season locally.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from datetime import datetime, timezone

import numpy as np

YEARS = (2005, 2010, 2015, 2020, 2025)
BAND_NAMES = ("blue", "green", "red", "nir", "swir1", "swir2")
SENSORS_BY_YEAR = {
    2005: ("LT05",),
    2010: ("LT05",),
    2015: ("LC08",),
    2020: ("LC08",),
    2025: ("LC08", "LC09"),
}
COLLECTIONS = {
    "LT05": "LANDSAT/LT05/C02/T1_L2",
    "LC08": "LANDSAT/LC08/C02/T1_L2",
    "LC09": "LANDSAT/LC09/C02/T1_L2",
}
BAND_MAPS = {
    "LT05": {
        "SR_B1": "blue", "SR_B2": "green", "SR_B3": "red",
        "SR_B4": "nir", "SR_B5": "swir1", "SR_B7": "swir2",
    },
    "LC08": {
        "SR_B2": "blue", "SR_B3": "green", "SR_B4": "red",
        "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2",
    },
    "LC09": {
        "SR_B2": "blue", "SR_B3": "green", "SR_B4": "red",
        "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2",
    },
}
# QA_PIXEL: fill, dilated cloud, cloud, shadow and snow for all sensors;
# bit 2 is cirrus only for Landsat 8/9 and is unused in Landsat 4/5/7.
QA_PIXEL_EXCLUDED_BITS = {
    "LT05": sum(1 << b for b in (0, 1, 3, 4, 5)),
    "LC08": sum(1 << b for b in (0, 1, 2, 3, 4, 5)),
    "LC09": sum(1 << b for b in (0, 1, 2, 3, 4, 5)),
}
# QA_RADSAT bit positions for the six selected optical bands, in BAND_NAMES
# order. Other bands' saturation flags do not invalidate these measurements.
QA_RADSAT_USED_BITS = {
    "LT05": (0, 1, 2, 3, 4, 6),
    "LC08": (1, 2, 3, 4, 5, 6),
    "LC09": (1, 2, 3, 4, 5, 6),
}
QA_RADSAT_OPTICAL_JOINT_MASK = {
    sensor: sum(1 << bit for bit in bits)
    for sensor, bits in QA_RADSAT_USED_BITS.items()
}
# Landsat 1–7 bit 9 is a dropped pixel; Landsat 8–9 bit 11 is terrain
# occlusion. These are not band saturation bits, but both mark unusable pixels.
QA_RADSAT_INVALID_FLAG_BITS = {"LT05": (9,), "LC08": (11,), "LC09": (11,)}
SR_SCALE = 0.0000275
SR_OFFSET = -0.2
RELEASE_VERSION = "lulc_v8"
PREVIOUS_RELEASE_VERSION = "aligned_v4"
SUPERSEDES_LULC_RELEASE = "lulc_v7"


def wilson_interval(successes: int, support: int, z: float = 1.959963984540054):
    """Wilson score interval; returns undefined bounds when support is zero."""
    if support <= 0:
        return None, None
    p = successes / support
    den = 1 + z * z / support
    center = (p + z * z / (2 * support)) / den
    half = z * np.sqrt((p * (1 - p) + z * z / (4 * support)) / support) / den
    return max(0.0, float(center - half)), min(1.0, float(center + half))


def sensor_for_year(year: int) -> tuple[str, ...]:
    try:
        return SENSORS_BY_YEAR[int(year)]
    except (KeyError, ValueError):
        raise ValueError(f"unsupported LULC year: {year}") from None


def window_for_year(year: int) -> tuple[str, str]:
    if int(year) not in SENSORS_BY_YEAR:
        raise ValueError(f"unsupported LULC year: {year}")
    return f"{int(year)}-01-01", f"{int(year)}-05-01"


def mask_qa_numpy(sensor: str, qa_pixel, qa_radsat=None):
    """Return a common clear QA mask; bit 7 (water) is intentionally retained."""
    if sensor not in QA_PIXEL_EXCLUDED_BITS:
        raise ValueError(f"unsupported Landsat sensor: {sensor}")
    qa_pixel = np.asarray(qa_pixel)
    clear = (qa_pixel & QA_PIXEL_EXCLUDED_BITS[sensor]) == 0
    if qa_radsat is not None:
        qa_radsat = np.asarray(qa_radsat)
        if qa_radsat.shape != qa_pixel.shape:
            raise ValueError("QA_PIXEL and QA_RADSAT shapes differ")
        saturation_mask = sum(1 << bit for bit in QA_RADSAT_USED_BITS[sensor])
        invalid_mask = saturation_mask | sum(
            1 << bit for bit in QA_RADSAT_INVALID_FLAG_BITS[sensor]
        )
        clear &= (qa_radsat & invalid_mask) == 0
    return clear


def mask_used_band_saturation_numpy(sensor: str, qa_radsat):
    """Return per-band validity, preserving clear bands in partially saturated pixels."""
    if sensor not in QA_RADSAT_USED_BITS:
        raise ValueError(f"unsupported Landsat sensor: {sensor}")
    qa_radsat = np.asarray(qa_radsat)
    return np.stack([(qa_radsat & (1 << bit)) == 0
                     for bit in QA_RADSAT_USED_BITS[sensor]], axis=-1)


def mask_joint_optical_saturation_numpy(sensor: str, qa_radsat):
    """Match the producer's six-band joint optical saturation rule."""
    if sensor not in QA_RADSAT_OPTICAL_JOINT_MASK:
        raise ValueError(f"unsupported Landsat sensor: {sensor}")
    qa_radsat = np.asarray(qa_radsat)
    return (qa_radsat & QA_RADSAT_OPTICAL_JOINT_MASK[sensor]) == 0


def validate_scene_count(count: int, sensor: str, start: str, end: str):
    if int(count) <= 0:
        raise ValueError(f"empty composite: {sensor} has no L2SP scenes in [{start}, {end})")
    return int(count)


def validate_band_names(present):
    missing = [band for band in BAND_NAMES if band not in present]
    if missing:
        raise ValueError(f"missing bands: {missing}")
    return tuple(present)


def ee_prepare_observation(ee, image, sensor: str):
    """Scale SR once after the shared joint six-band optical observation mask."""
    if sensor not in BAND_MAPS:
        raise ValueError(f"unsupported Landsat sensor: {sensor}")
    mapping = BAND_MAPS[sensor]
    qa_clear = image.select("QA_PIXEL").bitwiseAnd(
        QA_PIXEL_EXCLUDED_BITS[sensor]
    ).eq(0)
    saturation = image.select("QA_RADSAT")
    sensor_clear = saturation.bitwiseAnd(sum(
        1 << bit for bit in QA_RADSAT_INVALID_FLAG_BITS[sensor]
    )).eq(0)
    source_stack = image.select(list(mapping))
    joint_source_valid = source_stack.mask().reduce(ee.Reducer.min())
    joint_dn_valid = source_stack.gt(0).reduce(ee.Reducer.min())
    joint_saturation_clear = saturation.bitwiseAnd(
        QA_RADSAT_OPTICAL_JOINT_MASK[sensor]
    ).eq(0)
    optical_valid = (qa_clear.And(sensor_clear).And(joint_source_valid)
                     .And(joint_dn_valid).And(joint_saturation_clear))
    scaled = []
    for source_band, output_band in mapping.items():
        source = image.select(source_band)
        scaled.append(source.multiply(SR_SCALE).add(SR_OFFSET)
                      .rename(output_band).updateMask(optical_valid))
    result = ee.Image.cat(scaled)
    return result.copyProperties(image, [
        "system:index", "system:time_start", "LANDSAT_PRODUCT_ID",
        "SPACECRAFT_ID", "PROCESSING_LEVEL", "WRS_PATH", "WRS_ROW",
    ])


def build_composite(ee, aoi, year: int, sensors=None, grid=None):
    """Build a Jan–Apr L2SP median and return scene-level provenance."""
    start, end = window_for_year(year)
    sensors = tuple(sensors or sensor_for_year(year))
    if not sensors or any(sensor not in COLLECTIONS for sensor in sensors):
        raise ValueError(f"invalid sensor selection for {year}: {sensors}")
    if int(year) != 2025 and sensors != sensor_for_year(year):
        raise ValueError(f"sensor override is allowed only for 2025, got {year}: {sensors}")
    collections = []
    for sensor in sensors:
        source = (ee.ImageCollection(COLLECTIONS[sensor]).filterBounds(aoi)
                  .filterDate(start, end)
                  .filter(ee.Filter.eq("PROCESSING_LEVEL", "L2SP"))
                  .sort("system:time_start"))
        count = int(source.size().getInfo())
        validate_scene_count(count, sensor, start, end)
        collections.append(source.map(
            lambda image, selected=sensor: ee_prepare_observation(ee, image, selected)
        ))
    merged = collections[0]
    for collection in collections[1:]:
        merged = merged.merge(collection)
    count = int(merged.size().getInfo())
    if count == 0:
        raise ValueError(f"empty composite: no scenes in [{start}, {end})")
    raw = []
    scene_counts = {}
    for sensor in sensors:
        source = (ee.ImageCollection(COLLECTIONS[sensor]).filterBounds(aoi)
                  .filterDate(start, end)
                  .filter(ee.Filter.eq("PROCESSING_LEVEL", "L2SP"))
                  .sort("system:time_start"))
        records = source.toList(source.size()).map(
            lambda image: ee.Image(image).toDictionary([
                "system:index", "system:time_start", "LANDSAT_PRODUCT_ID",
                "SPACECRAFT_ID", "PROCESSING_LEVEL",
            ])
        ).getInfo()
        scene_counts[sensor] = len(records)
        for record in records:
            record["sensor"] = sensor
            record["date"] = datetime.fromtimestamp(
                record["system:time_start"] / 1000, tz=timezone.utc
            ).date().isoformat()
            raw.append(record)
    raw.sort(key=lambda item: item["system:time_start"])
    ids = [item.get("LANDSAT_PRODUCT_ID") or item["system:index"] for item in raw]
    dates = sorted({item["date"] for item in raw})
    composite = merged.median().select(list(BAND_NAMES)).clip(aoi)
    if grid is not None:
        composite = composite.reproject(ee.Projection(grid["crs"], grid["transform"]))
    present = composite.bandNames().getInfo()
    validate_band_names(present)
    metadata = {
        "year": int(year), "sensors": list(sensors), "scene_ids": ids,
        "source_release_id": f"LANDSAT_C2_T1_L2_{year}_{'+'.join(sensors)}",
        "scenes": [{"id": item.get("LANDSAT_PRODUCT_ID") or item["system:index"],
                    "date": item["date"], "sensor": item["sensor"],
                    "processing_level": item.get("PROCESSING_LEVEL", "L2SP")}
                   for item in raw],
        "scene_dates": dates, "scene_count": len(raw),
        "scene_count_by_sensor": scene_counts, "start_inclusive": start,
        "end_exclusive": end, "processing_level": "L2SP",
        "band_mapping": {sensor: BAND_MAPS[sensor] for sensor in sensors},
        "scale": SR_SCALE, "offset": SR_OFFSET,
        "qa_pixel_excluded_bits": {sensor: QA_PIXEL_EXCLUDED_BITS[sensor] for sensor in sensors},
        "qa_radsat_used_bits": {sensor: list(QA_RADSAT_USED_BITS[sensor]) for sensor in sensors},
        "qa_radsat_invalid_flag_bits": {sensor: list(QA_RADSAT_INVALID_FLAG_BITS[sensor]) for sensor in sensors},
    }
    return composite, metadata


def validate_shared_scene_inventory(provenance: dict, shared: dict, year: int, sensors):
    """Require exact scene/date parity with Dayal v2 when that contract exists."""
    if shared.get("shared_contract_status") != "validated_shared_contract_v2_metadata":
        return {"status": "not_checked_shared_contract_v2_unavailable"}
    sensors = tuple(sensors)
    variant = "primary"
    if int(year) == 2025 and sensors == ("LC08",):
        variant = "l8_only"
    elif int(year) == 2025 and sensors == ("LC09",):
        variant = "l9_only"
    key = str(year) if variant == "primary" else f"{year}_{variant}"
    expected = shared.get("producer_scene_inventory", {}).get(key)
    if expected is None:
        raise ValueError(f"shared scene inventory missing for {year}/{variant}")
    actual_pairs = sorted((scene["id"], scene["date"]) for scene in provenance.get("scenes", []))
    expected_pairs = sorted((scene["id"], scene["date"]) for scene in expected)
    if actual_pairs != expected_pairs:
        missing_from_lulc = sorted(set(expected_pairs) - set(actual_pairs))
        extra_in_lulc = sorted(set(actual_pairs) - set(expected_pairs))
        raise ValueError(
            f"LULC source scenes differ from shared_contract_v2 for {year}/{variant}; "
            f"missing={missing_from_lulc}, extra={extra_in_lulc}"
        )
    return {
        "status": "scene_ids_and_dates_match",
        "shared_contract_version": "shared_contract_v2",
        "year": int(year), "variant": variant, "scene_count": len(actual_pairs),
    }


def validate_feature_frame(frame, expected_rows: int, require_support=False):
    """Reject absent bands, empty/invalid samples, and zero-support training input."""
    missing = [band for band in BAND_NAMES if band not in frame.columns]
    if missing:
        raise ValueError(f"missing bands: {missing}")
    if require_support and frame.empty:
        raise ValueError("zero valid support")
    if frame.empty:
        raise ValueError("empty composite: no valid samples")
    features = frame.loc[:, list(BAND_NAMES)].to_numpy(dtype=float)
    if not np.isfinite(features).all():
        raise ValueError("invalid samples: non-finite reflectance")
    if len(frame) != expected_rows:
        raise ValueError(f"invalid samples: expected {expected_rows}, found {len(frame)}")
    if require_support and len(frame) == 0:
        raise ValueError("zero valid support")
    return frame


def validate_release_identity(version: str, old_version: str = PREVIOUS_RELEASE_VERSION):
    if not version or version == old_version:
        raise ValueError("new versioned release must differ from the previous release")
    if version in ("v1", "aligned_v4", "final"):
        raise ValueError("new versioned release must use an explicit new release ID")
    return version


def _validate_shared_v2(repo_root: Path, grid: dict):
    """Load and validate Dayal's versioned producer contract when present.

    LULC imagery is built from the Landsat catalog, so these records are used
    to bind the LULC source scenes and grid to the shared producer release.
    They are not treated as proof that two independently masked composites
    are pixel-identical.
    """
    contract_path = repo_root / "results/prep/shared_contract_v2/contract.json"
    manifest_path = repo_root / "manifests/dayal_shared_contract_v2.csv"
    if not contract_path.exists() and not manifest_path.exists():
        return None
    if not contract_path.exists() or not manifest_path.exists():
        raise ValueError("incomplete shared_contract_v2: contract and manifest are both required")

    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    contract_sha256 = hashlib.sha256(contract_path.read_bytes()).hexdigest()
    producer_grid = contract
    expected_transform = [30, 0, 776640, 0, -30, 1433340]
    if (contract.get("contract_version") != "shared_contract_v2"
            or producer_grid.get("grid_id") != grid.get("grid_id")
            or producer_grid.get("crs") != "EPSG:32643"
            or producer_grid.get("transform") != expected_transform
            or producer_grid.get("width") != 1100
            or producer_grid.get("height") != 1120):
        raise ValueError("shared_contract_v2 grid/release does not match the confirmed LULC grid")

    season = producer_grid.get("season", {})
    if (season.get("annual_start_month_day") != "01-01"
            or season.get("annual_end_month_day_exclusive") != "05-01"):
        raise ValueError("shared_contract_v2 does not declare the agreed January-April window")
    source = contract.get("source_contract", {})
    if source.get("processing_level") != "L2SP":
        raise ValueError("shared_contract_v2 processing level is not L2SP")
    declared_sensors = source.get("sensor_by_year", {})
    expected_sensors_by_year = {str(year): list(SENSORS_BY_YEAR[year]) for year in YEARS}
    if declared_sensors != expected_sensors_by_year:
        raise ValueError("shared_contract_v2 sensor-by-year rule differs from the agreed LULC rule")

    required = {
        (year, "primary") for year in YEARS
    } | {(2025, "l8_only"), (2025, "l9_only")}
    rows = {}
    with manifest_path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            if row.get("scope") != "final" or row.get("product") != "stack":
                continue
            key = (int(row["year"]), row.get("variant", "primary"))
            if key in rows:
                raise ValueError(f"duplicate shared stack manifest entry: {key}")
            rows[key] = row
    missing = sorted(required - set(rows))
    if missing:
        raise ValueError(f"shared_contract_v2 manifest is missing stack entries: {missing}")

    release_ids = {}
    for year, variant in sorted(required):
        row = rows[(year, variant)]
        expected_start, expected_end = window_for_year(year)
        if (row.get("version") != "shared_contract_v2"
                or row.get("status") != "producer_verified"
                or row.get("grid_id") != grid.get("grid_id")
                or row.get("crs") != "EPSG:32643"
                or row.get("band_order") != "blue,green,red,nir,swir1,swir2,lst_k"
                or row.get("start_inclusive") != expected_start
                or row.get("end_exclusive") != expected_end
                or row.get("asset_uri") != (
                    f"projects/gis-landcover-bengaluru-515517/assets/final/"
                    f"shared_contract_v2/{variant}/stack_{year}"
                )):
            raise ValueError(f"shared_contract_v2 stack metadata mismatch for {(year, variant)}")
        try:
            count = int(row["scene_count"])
        except (KeyError, TypeError, ValueError):
            count = 0
        if count <= 0:
            raise ValueError(f"shared_contract_v2 has no scenes for {(year, variant)}")
        key = str(year) if variant == "primary" else f"{year}_{variant}"
        release_ids[key] = {
            "version": row["version"], "asset_uri": row["asset_uri"],
            "commit": row.get("commit"), "producer_dates": row["start_inclusive"],
            "start_inclusive": row["start_inclusive"],
            "end_exclusive": row["end_exclusive"],
            "scene_count": count, "variant": variant,
            "source_manifest_release_id": contract.get("export_contract", {}).get("release"),
        }

    scenes_root = repo_root / "results/prep/shared_contract_v2"
    inventories = {}
    producer_sensor_name = {"LT05": "LANDSAT_5", "LC08": "LANDSAT_8", "LC09": "LANDSAT_9"}
    for year, variant in sorted(required):
        path_variant = "primary" if variant == "primary" else variant
        path = scenes_root / path_variant / str(year) / "scenes.json"
        if not path.exists():
            raise ValueError(f"shared_contract_v2 scene inventory is missing: {path.relative_to(repo_root)}")
        inventory = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(inventory, list)
                or len(inventory) != int(rows[(year, variant)]["scene_count"])):
            raise ValueError(f"shared_contract_v2 scene inventory count mismatch for {(year, variant)}")
        scenes = []
        for scene in inventory:
            product_id = scene.get("LANDSAT_PRODUCT_ID")
            if not product_id or scene.get("PROCESSING_LEVEL") != "L2SP":
                raise ValueError(f"invalid shared scene record for {(year, variant)}: {scene}")
            date = str(scene.get("acquisition_utc", ""))[:10]
            start, end = window_for_year(year)
            if not (start <= date < end):
                raise ValueError(f"shared scene date outside agreed window: {product_id} ({date})")
            scenes.append({"id": product_id, "date": date,
                           "processing_level": scene["PROCESSING_LEVEL"]})
        expected_sensors = (SENSORS_BY_YEAR[year] if variant == "primary" else
                            ("LC08",) if variant == "l8_only" else ("LC09",))
        actual_sensor_counts = Counter(scene["id"][:4] for scene in scenes)
        if set(actual_sensor_counts) != set(expected_sensors):
            raise ValueError(f"shared_contract_v2 sensor composition mismatch for {(year, variant)}")
        reported_counts = json.loads(rows[(year, variant)].get("sensor_scene_counts_json") or "{}")
        normalized_counts = {
            sensor: int(reported_counts.get(producer_sensor_name[sensor], 0))
            for sensor in expected_sensors
        }
        if dict(actual_sensor_counts) != normalized_counts:
            raise ValueError(f"shared_contract_v2 scene sensor counts mismatch for {(year, variant)}")
        inventories[str(year) if variant == "primary" else f"{year}_{variant}"] = scenes
    for release in release_ids.values():
        release["contract_sha256"] = contract_sha256
        release["contract_version"] = "shared_contract_v2"
        release["grid_id"] = producer_grid["grid_id"]
    return {
        "status": "validated_shared_contract_v2_metadata",
        "contract_version": "shared_contract_v2",
        "contract_sha256": contract_sha256,
        "source_manifest_release_ids": release_ids,
        "producer_scene_inventory": inventories,
        "producer_season_metadata_available": True,
        "producer_window_conflicts": [],
    }


def load_shared_contract(repo_root: Path):
    """Validate the frozen grid and prefer Dayal's complete v2 source contract.

    A legacy-only checkout remains usable under the fixed LULC window, but is
    explicitly marked unverified. When v2 is available, its grid, dates,
    sensors, manifest rows, and seven scene inventories must pass validation.
    """
    repo_root = Path(repo_root)
    grid = json.loads((repo_root / "config/grid.json").read_text(encoding="utf-8"))
    expected_transform = [30, 0, 776640, 0, -30, 1433340]
    if (grid.get("crs") != "EPSG:32643" or grid.get("transform") != expected_transform
            or grid.get("width") != 1100 or grid.get("height") != 1120):
        raise ValueError("shared grid does not match the confirmed LULC grid")
    contract_root = Path(os.environ.get("GIS_LULC_SHARED_CONTRACT_ROOT", repo_root))
    shared_v2 = _validate_shared_v2(contract_root, grid)
    release_ids = {}
    producer_window_conflicts = []
    producer_window_metadata_available = False
    manifest = repo_root / "manifests/dayal.csv"
    if shared_v2 is None and manifest.exists():
        with manifest.open(newline="", encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                if row.get("product") == "stack" and row.get("scope") == "final" and row.get("status") == "ready":
                    year = int(row["year"])
                    if year in YEARS:
                        expected_window = window_for_year(year)
                        producer_window = (row.get("start_inclusive"), row.get("end_exclusive"))
                        if all(producer_window) and producer_window != expected_window:
                            producer_window_conflicts.append({
                                "year": year, "producer_window": producer_window,
                                "lulc_window": expected_window,
                            })
                        if all(producer_window):
                            producer_window_metadata_available = True
                        release_ids[str(year)] = {
                            "version": row.get("version"),
                            "asset_uri": row.get("asset_uri"),
                            "commit": row.get("commit"),
                            "producer_dates": row.get("start_inclusive"),
                        }
    result = {
        "grid_id": grid.get("grid_id"), "crs": grid["crs"],
        "transform": grid["transform"], "width": grid["width"], "height": grid["height"],
        "aoi_version": grid.get("aoi_version"),
        "window_rule": "January 1 inclusive to May 1 exclusive",
        "repository_configured_window": grid.get("season", {}),
        "repository_window_conflict": grid.get("season", {}).get("end_exclusive") not in (None, "2020-05-01"),
        "producer_window_conflicts": producer_window_conflicts,
        "source_manifest_release_ids": release_ids,
        "producer_season_metadata_available": producer_window_metadata_available,
        "expected_shared_schema": ["release_id", "year", "sensors", "scene_ids", "scene_dates",
                                    "start_inclusive", "end_exclusive", "processing_level", "grid_id", "crs", "transform", "width", "height"],
        "shared_contract_status": "legacy_manifest_only" if shared_v2 is None else shared_v2["status"],
        "contract_version": None if shared_v2 is None else shared_v2["contract_version"],
        "producer_scene_inventory": {} if shared_v2 is None else shared_v2["producer_scene_inventory"],
        "producer_contract_note": (
            "Shared contract v2 is present and its grid, season, stack manifest, and scene inventories passed schema validation. This metadata match does not prove pixelwise equality of independently masked composites."
            if shared_v2 is not None else
            "Shared contract v2 is not present in this checkout. The adapter applies the fixed LULC window and records legacy producer provenance only; v1/v2 equivalence remains unverified."
        ),
    }
    if shared_v2 is not None:
        result.update(shared_v2)
        result["source_manifest_release_ids"] = shared_v2["source_manifest_release_ids"]
        result["producer_window_metadata_available"] = True
    return result
