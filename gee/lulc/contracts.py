"""Shared input and validation rules for Parth's versioned LULC pipeline.

The producer contract owns the grid. This adapter checks that grid and reads
available producer release IDs while applying the agreed LULC season locally.
"""

from __future__ import annotations

import csv
import json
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
# Landsat 1–7 bit 9 is a dropped pixel; Landsat 8–9 bit 11 is terrain
# occlusion. These are not band saturation bits, but both mark unusable pixels.
QA_RADSAT_INVALID_FLAG_BITS = {"LT05": (9,), "LC08": (11,), "LC09": (11,)}
SR_SCALE = 0.0000275
SR_OFFSET = -0.2
RELEASE_VERSION = "lulc_v5"
PREVIOUS_RELEASE_VERSION = "aligned_v4"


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
    """Scale selected Collection 2 SR bands once and apply sensor-aware masks."""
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
    scaled = []
    for source_band, output_band, bit in zip(
        mapping, mapping.values(), QA_RADSAT_USED_BITS[sensor]
    ):
        source = image.select(source_band)
        valid = qa_clear.And(sensor_clear).And(source.mask()).And(
            saturation.bitwiseAnd(1 << bit).eq(0)
        )
        scaled.append(source.multiply(SR_SCALE).add(SR_OFFSET)
                      .rename(output_band).updateMask(valid))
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


def load_shared_contract(repo_root: Path):
    """Validate the frozen shared grid/AOI and capture available Dayal release IDs.

    Older producer manifests do not carry scene dates or season metadata. The
    LULC adapter therefore reports those fields as absent and always applies
    its explicit Jan 1 inclusive–May 1 exclusive agreement.
    """
    repo_root = Path(repo_root)
    grid = json.loads((repo_root / "config/grid.json").read_text(encoding="utf-8"))
    expected_transform = [30, 0, 776640, 0, -30, 1433340]
    if (grid.get("crs") != "EPSG:32643" or grid.get("transform") != expected_transform
            or grid.get("width") != 1100 or grid.get("height") != 1120):
        raise ValueError("shared grid does not match the confirmed LULC grid")
    release_ids = {}
    producer_window_conflicts = []
    producer_window_metadata_available = False
    manifest = repo_root / "manifests/dayal.csv"
    if manifest.exists():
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
    return {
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
        "producer_contract_note": "Current manifest lacks scene dates/sensor/season metadata and config/grid.json carries a conflicting old window; apply the LULC fixed window and record actual catalog scenes without changing shared config.",
    }
