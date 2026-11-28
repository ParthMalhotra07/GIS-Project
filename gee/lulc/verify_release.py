#!/usr/bin/env python3
"""Poll, reopen, and verify every EE Asset and Drive export for the current LULC release."""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import time
from pathlib import Path

import ee
import numpy as np
import pandas as pd
from PIL import Image
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gee.lulc.contracts import BAND_NAMES, RELEASE_VERSION, load_shared_contract

PROJECT_ID = "gis-landcover-bengaluru-515517"
OUTPUT_DIR = ROOT / "results" / "lulc" / "release" / RELEASE_VERSION
CLASS_CODES = {1, 2, 3, 4}


def _read_csv(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        return list(reader.fieldnames or []), list(reader)


def _write_csv(path, fields, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _poll(ee, tasks, interval):
    ids = [item.get("asset_task_id") for item in tasks] + [item.get("drive_task_id") for item in tasks]
    ids = [task_id for task_id in ids if task_id]
    if len(tasks) != 7 or len(ids) != 14:
        raise RuntimeError(f"Expected 7 map variants and 14 export tasks; found {len(tasks)} records/{len(ids)} task IDs")
    states = {}
    while True:
        statuses = ee.data.getTaskStatus(ids)
        states = {item.get("id"): item for item in statuses}
        summary = [(item.get("description"), item.get("state"), item.get("progress")) for item in statuses]
        print("TASK_STATUS", json.dumps(summary), flush=True)
        failed = [item for item in statuses if item.get("state") in {"FAILED", "CANCELLED", "CANCEL_REQUESTED"}]
        if failed:
            raise RuntimeError("Earth Engine exports failed: " + json.dumps(failed, sort_keys=True))
        if len(states) == len(ids) and all(item.get("state") == "COMPLETED" for item in statuses):
            return states
        time.sleep(interval)


def _projection_and_aoi(shared, ee):
    grid_doc = json.loads((ROOT / "config" / "grid.json").read_text(encoding="utf-8"))
    aoi_doc = json.loads((ROOT / "config" / "aoi.geojson").read_text(encoding="utf-8"))
    ring = aoi_doc["features"][0]["geometry"]["coordinates"][0]
    west, south = min(p[0] for p in ring), min(p[1] for p in ring)
    east, north = max(p[0] for p in ring), max(p[1] for p in ring)
    projection = ee.Projection(grid_doc["crs"], grid_doc["transform"])
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    inside = (lonlat.select("longitude").gte(west).And(lonlat.select("longitude").lte(east))
              .And(lonlat.select("latitude").gte(south))
              .And(lonlat.select("latitude").lte(north)))
    bounds = grid_doc["bounds"]
    region = ee.Geometry.Rectangle(
        [bounds[0] + 1, bounds[1] + 1, bounds[2] - 1, bounds[3] - 1],
        grid_doc["crs"], False,
    )
    return grid_doc, aoi_doc, projection, inside, region


def _validate_asset(ee, row, expected_samples, grid, projection, inside, region):
    asset_id = row["asset_uri"]
    info = ee.Image(asset_id).getInfo()
    if len(info.get("bands", [])) != 1:
        raise ValueError(f"{asset_id}: expected exactly one class band")
    band = info["bands"][0]
    props = info.get("properties", {})
    expected = {
        "release_id": RELEASE_VERSION, "year": int(row["year"]),
        "variant": row["variant"], "model_family": row["model_family"],
        "grid_id": grid["grid_id"],
        "aoi_version": grid.get("aoi_version"),
        "crs": grid["crs"], "transform_json": json.dumps(grid["transform"]),
        "width": grid["width"], "height": grid["height"], "nodata": 0,
        "source_release_id": row["source_release_id"],
        "shared_grid_release_id": row["shared_grid_release_id"],
        "start_inclusive": row["start_inclusive"], "end_exclusive": row["end_exclusive"],
        "processing_level": "L2SP", "scene_count": int(row["scene_count"]),
        "sensors_json": row["sensors"], "scene_ids_json": row["scene_ids"],
        "scene_dates_json": row["scene_dates"],
        "scene_count_by_sensor_json": row["scene_count_by_sensor"],
        "scene_inventory_json": row["scene_inventory"],
        "band_mapping_json": row["band_mapping"],
        "mask_rule": row["mask_rule"],
        "class_codes": "0=nodata,1=built-up,2=vegetation,3=agriculture/barren,4=water",
        "valid_pixel_count": int(row["valid_pixel_count"]),
        "class_pixel_counts_json": row["class_pixel_counts"],
        "class_fractions_valid_support_json": row["class_fractions_valid_support"],
        "qa_pixel_excluded_bits_json": row["qa_pixel_excluded_bits"],
        "qa_radsat_used_bits_json": row["qa_radsat_used_bits"],
        "qa_radsat_invalid_flag_bits_json": row["qa_radsat_invalid_flag_bits"],
        "sr_scale": float(row["scale"]), "sr_offset": float(row["offset"]),
        "model_parameters_json": row["model_parameters"],
    }
    mismatches = {key: {"expected": value, "actual": props.get(key)}
                  for key, value in expected.items() if props.get(key) != value}
    if mismatches:
        raise ValueError(f"{asset_id}: source properties mismatch: {mismatches}")
    if band.get("id") != "class_id":
        raise ValueError(f"{asset_id}: wrong class band {band.get('id')}")
    if band.get("crs") != grid["crs"] or band.get("crs_transform") != grid["transform"]:
        raise ValueError(f"{asset_id}: CRS or affine transform mismatch")
    if band.get("dimensions") != [grid["width"], grid["height"]]:
        raise ValueError(f"{asset_id}: raster dimensions mismatch: {band.get('dimensions')}")
    if band.get("data_type", {}).get("precision") != "int":
        raise ValueError(f"{asset_id}: class band is not integer typed")

    image = ee.Image(asset_id).select("class_id")
    valid = image.gt(0).And(inside)
    reduce = dict(geometry=region, crs=grid["crs"], crsTransform=grid["transform"],
                  maxPixels=10_000_000, tileScale=4)
    support = int(valid.unmask(0).reduceRegion(
        ee.Reducer.sum().unweighted(), **reduce
    ).getInfo().get("class_id", 0))
    histogram = image.updateMask(valid).reduceRegion(
        ee.Reducer.frequencyHistogram(), **reduce
    ).getInfo().get("class_id", {})
    class_counts = {str(code): int(histogram.get(str(code), histogram.get(code, 0)))
                    for code in sorted(CLASS_CODES)}
    if support != int(row["valid_pixel_count"]):
        raise ValueError(f"{asset_id}: valid pixel support differs from the pre-export result")
    if class_counts != json.loads(row["class_pixel_counts"]):
        raise ValueError(f"{asset_id}: per-class pixel counts differ from pre-export result")
    if set(map(int, histogram.keys())) - CLASS_CODES:
        raise ValueError(f"{asset_id}: unexpected class codes in reopened asset: {histogram}")
    if sum(class_counts.values()) != support:
        raise ValueError(f"{asset_id}: masked/valid support does not reconcile to class histogram")

    samples = expected_samples[asset_id]["samples"]
    points = [ee.Feature(ee.Geometry.Point([item["lon"], item["lat"]]),
                         {"point_id": item["point_id"]}) for item in samples]
    observed = image.unmask(0, False).sampleRegions(
        collection=ee.FeatureCollection(points), properties=["point_id"],
        projection=projection, geometries=False,
    ).getInfo().get("features", [])
    by_id = {item["properties"]["point_id"]: int(item["properties"]["class_id"])
             for item in observed}
    differences = [{"point_id": item["point_id"], "expected": item["class_id"],
                    "observed": by_id.get(item["point_id"])}
                   for item in samples if by_id.get(item["point_id"]) != item["class_id"]]
    if differences:
        raise ValueError(f"{asset_id}: sample values differ from computed image: {differences}")
    return {
        "asset_uri": asset_id, "band": band["id"], "crs": band["crs"],
        "transform": band["crs_transform"], "dimensions": band["dimensions"],
        "data_type": band["data_type"], "nodata": props.get("nodata"),
        "masked_nodata_support_reconciled": True, "valid_pixel_count": support,
        "class_pixel_counts": class_counts, "source_properties_verified": True,
        "sample_count": len(samples), "sample_values_match": True,
    }


def _validate_drive(ee, service, folder_id, task, grid, expected_samples):
    file_name = task["drive_uri"].rsplit("/", 1)[-1]
    result = service.files().list(
        q=f"name = '{file_name}' and '{folder_id}' in parents and trashed = false",
        spaces="drive", pageSize=20,
        fields="files(id,name,mimeType,size,webViewLink)",
    ).execute()
    files = result.get("files", [])
    if len(files) != 1:
        raise ValueError(f"Expected one Drive output {file_name}; found {len(files)}")
    drive_file = files[0]
    if int(drive_file.get("size", 0)) <= 0:
        raise ValueError(f"Drive output is empty: {file_name}")
    record = {"file_id": drive_file["id"], "name": file_name,
              "size_bytes": int(drive_file["size"]), "mime_type": drive_file.get("mimeType"),
              "status": "completed_and_present"}
    with tempfile.TemporaryDirectory(prefix=f"{RELEASE_VERSION}_drive_") as temp_dir:
        import io

        request = service.files().get_media(fileId=drive_file["id"])
        local_path = Path(temp_dir) / file_name
        with local_path.open("wb") as stream:
            downloader = MediaIoBaseDownload(stream, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()
        with Image.open(local_path) as raster:
            if raster.size != (grid["width"], grid["height"]):
                raise ValueError(f"Drive GeoTIFF dimensions mismatch: {raster.size}")
            tags = raster.tag_v2
            nodata = str(tags.get(42113, "")).strip("\x00 ")
            if nodata != "0":
                raise ValueError(f"Drive GeoTIFF nodata tag must be 0, found {nodata!r}")
            scale = tags.get(33550)
            tiepoint = tags.get(33922)
            if not scale or not tiepoint:
                raise ValueError("Drive GeoTIFF is missing pixel scale/tiepoint tags")
            got_transform = [float(scale[0]), 0.0, float(tiepoint[3]),
                             0.0, -float(scale[1]), float(tiepoint[4])]
            if not np.allclose(got_transform, grid["transform"], rtol=0, atol=1e-7):
                raise ValueError(f"Drive GeoTIFF transform mismatch: {got_transform}")
            geokeys = tags.get(34735, ())
            epsg = None
            if len(geokeys) >= 4:
                count = int(geokeys[3])
                for start in range(4, 4 + count * 4, 4):
                    if int(geokeys[start]) == 3072:
                        epsg = int(geokeys[start + 3])
            if epsg != 32643:
                raise ValueError(f"Drive GeoTIFF EPSG code mismatch: {epsg}")
            values = set(np.unique(np.asarray(raster)).astype(int).tolist())
            if not values.issubset({0, 1, 2, 3, 4}):
                raise ValueError(f"Drive GeoTIFF contains unrecognized class values: {sorted(values)}")
            array = np.asarray(raster)
            sample_list = expected_samples[task["asset_uri"]]["samples"]
            point_features = ee.FeatureCollection([
                ee.Feature(ee.Geometry.Point([sample["lon"], sample["lat"]]),
                           {"point_id": sample["point_id"]})
                for sample in sample_list
            ]).map(lambda feature: feature.set(
                "projected_xy", feature.geometry().transform(ee.Projection(grid["crs"]), 0.001).coordinates()
            ))
            projected = {
                item["properties"]["point_id"]: item["properties"]["projected_xy"]
                for item in point_features.getInfo().get("features", [])
            }
            sample_differences = []
            for sample in sample_list:
                x, y = projected[sample["point_id"]]
                col = int((x - got_transform[2]) // got_transform[0])
                row = int((got_transform[5] - y) // abs(got_transform[4]))
                actual = int(array[row, col]) if 0 <= row < array.shape[0] and 0 <= col < array.shape[1] else None
                if actual != sample["class_id"]:
                    sample_differences.append({"point_id": sample["point_id"],
                                               "expected": sample["class_id"], "actual": actual})
            if sample_differences:
                raise ValueError(f"Drive GeoTIFF sample values differ from computed map: {sample_differences}")
            record.update({"crs": f"EPSG:{epsg}", "transform": got_transform,
                           "nodata": int(nodata), "values": sorted(values),
                           "raster_reopened": True,
                           "sample_count": len(sample_list),
                           "sample_values_match": True})
    return record


def main(poll_interval=30):
    ee.Initialize(project=PROJECT_ID)
    shared = load_shared_contract(ROOT)
    grid, aoi_doc, projection, inside, region = _projection_and_aoi(shared, ee)
    manifest_path = OUTPUT_DIR / "manifest.csv"
    tasks_path = OUTPUT_DIR / "tasks.json"
    fields, manifest = _read_csv(manifest_path)
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    states = _poll(ee, tasks, poll_interval)

    expected_samples = json.loads((OUTPUT_DIR / "expected_samples.json").read_text(encoding="utf-8"))
    destination = json.loads((OUTPUT_DIR / "drive_destination.json").read_text(encoding="utf-8"))
    drive = build("drive", "v3", credentials=ee.data.get_persistent_credentials(), cache_discovery=False)
    assets, drives = [], []
    for row, task in zip(manifest, tasks):
        assets.append(_validate_asset(ee, row, expected_samples, grid, projection, inside, region))
        drives.append(_validate_drive(ee, drive, destination["folder_id"], task, grid, expected_samples))
        status_by_id = {task_id: states[task_id].get("state")
                        for task_id in (task.get("asset_task_id"), task.get("drive_task_id")) if task_id}
        task["terminal_states"] = status_by_id
        task["status"] = "completed"
        row["status"] = "ready"
        row["quality_gate"] = "export_verified_independent_accuracy_blocked"
    _write_csv(manifest_path, fields, manifest)
    tasks_path.write_text(json.dumps(tasks, indent=2) + "\n", encoding="utf-8")

    # Preserve old records and update only the newly appended Parth release rows.
    parth_path = ROOT / "manifests" / "parth.csv"
    p_fields, p_rows = _read_csv(parth_path)
    for row in p_rows:
        if row.get("release_id") == RELEASE_VERSION:
            row["status"] = "ready"
            row["quality_gate"] = "export_verified_independent_accuracy_blocked"
    _write_csv(parth_path, p_fields, p_rows)
    result = {
        "release_id": RELEASE_VERSION,
        "producing_commit": manifest[0]["commit"],
        "export_tasks": len(states), "all_tasks_completed": True,
        "assets": assets, "drive_files": drives,
        "asset_validation": "passed", "drive_geotiff_validation": "passed",
        "independent_accuracy": "blocked_not_evaluated_spectral_labels_only",
        "quality_gate": "export_validated_accuracy_gate_blocked",
    }
    (OUTPUT_DIR / "verification.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("VERIFICATION_COMPLETE", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
