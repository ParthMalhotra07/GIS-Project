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


def _recover_manifest(ee, fields, tasks):
    """Rebuild export rows if an interrupted write left only the CSV header."""
    parth_path = ROOT / "manifests" / "parth.csv"
    _, parth_rows = _read_csv(parth_path)
    sources = {int(year): json.loads((OUTPUT_DIR / f"input_{year}.json").read_text(encoding="utf-8"))
               for year in (2005, 2010, 2015, 2020, 2025)}
    grid = json.loads((ROOT / "config" / "grid.json").read_text(encoding="utf-8"))
    labels = pd.read_csv(ROOT / "labels" / "labels.csv")
    task_by_asset = {item["asset_uri"]: item for item in tasks}
    sensitivity_path = OUTPUT_DIR / "sensitivity_2025.json"
    sensitivity = json.loads(sensitivity_path.read_text(encoding="utf-8")) if sensitivity_path.exists() else {}
    period_path = OUTPUT_DIR / "period_comparison_2020_2025.json"
    period = json.loads(period_path.read_text(encoding="utf-8")) if period_path.exists() else {}
    eligible = int(sensitivity.get("eligible_aoi_pixel_centers", 0))
    rows = []
    for source_row in parth_rows:
        if source_row.get("release_id") != RELEASE_VERSION:
            continue
        year, asset_id = int(source_row["year"]), source_row["asset_uri"]
        task = task_by_asset.get(asset_id)
        if not task:
            raise ValueError(f"Cannot recover manifest row without task IDs for {asset_id}")
        props = ee.Image(asset_id).getInfo().get("properties", {})
        input_meta = sources[year]
        sensors = json.loads(source_row["sensors"])
        # Per-sensor 2025 variants are checked against their own reopened asset
        # inventory; the primary year input document remains the shared source.
        source_values = dict(input_meta)
        for name in ("sensors_json", "scene_ids_json", "scene_dates_json", "scene_count_by_sensor_json",
                     "scene_inventory_json", "band_mapping_json", "qa_pixel_excluded_bits_json",
                     "qa_radsat_used_bits_json", "qa_radsat_invalid_flag_bits_json", "sr_scale", "sr_offset",
                     "model_parameters_json"):
            if name in props:
                source_values[name] = props[name]
        row = {name: "" for name in fields}
        row.update({
            "release_id": RELEASE_VERSION, "year": year, "variant": source_row["variant"],
            "model_family": source_row["model_family"], "sensors": source_row["sensors"],
            "scene_count": props.get("scene_count", input_meta["scene_count"]),
            "scene_count_by_sensor": source_values.get("scene_count_by_sensor_json", json.dumps(input_meta["scene_count_by_sensor"])),
            "scene_inventory": source_values.get("scene_inventory_json", json.dumps(input_meta["scenes"])),
            "scene_ids": source_row["scene_ids"], "scene_dates": source_row["scene_dates"],
            "start_inclusive": source_row["start_inclusive"], "end_exclusive": source_row["end_exclusive"],
            "processing_level": source_row["processing_level"], "band_mapping": source_row["band_mapping"],
            "qa_pixel_excluded_bits": source_values.get("qa_pixel_excluded_bits_json", json.dumps(input_meta["qa_pixel_excluded_bits"])),
            "qa_radsat_used_bits": source_values.get("qa_radsat_used_bits_json", json.dumps(input_meta["qa_radsat_used_bits"])),
            "qa_radsat_invalid_flag_bits": source_values.get("qa_radsat_invalid_flag_bits_json", json.dumps(input_meta["qa_radsat_invalid_flag_bits"])),
            "scale": source_values.get("sr_scale", input_meta["scale"]), "offset": source_values.get("sr_offset", input_meta["offset"]),
            "mask_rule": source_row["mask_rule"], "model_parameters": source_values.get("model_parameters_json", "{}"),
            "source_release_id": source_row["source_release_id"], "shared_grid_release_id": source_row["shared_grid_release_id"],
            "grid_id": source_row["grid_id"], "crs": source_row["crs"],
            "transform": json.dumps(grid["transform"]), "width": grid["width"], "height": grid["height"], "nodata": 0,
            "label_rows": input_meta["label_rows"], "valid_training_rows": input_meta["valid_sample_rows"],
            "training_class_support": json.dumps({str(k): int(v) for k, v in labels[labels.year == year].class_id.value_counts().items()}, sort_keys=True),
            "valid_pixel_count": source_row["valid_pixel_count"], "class_pixel_counts": source_row["class_pixel_counts"],
            "class_fractions_valid_support": source_row["class_fractions_valid_support"], "class_area_m2": source_row["class_area_m2"],
            "class_pixel_counts_common": "{}", "class_fractions_common_support": "{}",
            "eligible_aoi_pixel_centers": eligible,
            "valid_fraction": source_row["valid_fraction"], "common_valid_pixel_count": source_row["common_valid_pixel_count"],
            "quality_gate": "pending_export_reopen_and_independent_reference",
            "asset_uri": asset_id, "drive_uri": source_row["file_uri"],
            "asset_task_id": task["asset_task_id"], "drive_task_id": task["drive_task_id"],
            "status": "export_submitted", "commit": task["commit"],
        })
        if year == 2025:
            common = sensitivity.get("class_pixel_counts_on_common_support", {}).get(source_row["variant"], {})
            row["class_pixel_counts_common"] = json.dumps(common, sort_keys=True)
            row["class_fractions_common_support"] = json.dumps(
                sensitivity.get("class_fraction_on_common_support", {}).get(source_row["variant"], {}), sort_keys=True
            )
        elif year in (2020, 2025):
            row["common_valid_pixel_count"] = period.get("common_valid_pixel_count", "")
        rows.append(row)
    if len(rows) != 7:
        raise ValueError(f"Expected 7 manifest rows for recovery; found {len(rows)}")
    return rows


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
    projection = ee.Projection(grid_doc["crs"], grid_doc["transform"])
    aoi = ee.Geometry(aoi_doc["features"][0]["geometry"], None, False)
    geometry = aoi_doc["features"][0]["geometry"]
    ring = geometry.get("coordinates", [[]])[0]
    corners = {(float(point[0]), float(point[1])) for point in ring[:-1]}
    if geometry.get("type") != "Polygon" or len(geometry.get("coordinates", [])) != 1 or len(ring) != 5 or len(corners) != 4:
        raise ValueError("LULC center counting requires the confirmed single-ring rectangular AOI")
    xs, ys = zip(*corners)
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    inside = (lonlat.select("longitude").gte(min(xs)).And(lonlat.select("longitude").lte(max(xs)))
              .And(lonlat.select("latitude").gte(min(ys))).And(lonlat.select("latitude").lte(max(ys)))
              .rename("inside_aoi"))
    region = ee.Geometry.Rectangle(grid_doc["bounds"], grid_doc["crs"], False)
    return grid_doc, aoi_doc, projection, aoi, inside, region


def _validate_asset(ee, row, expected_samples, grid, projection, aoi, inside, region):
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
    valid = image.gt(0)
    reduce = dict(geometry=region, crs=grid["crs"], crsTransform=grid["transform"],
                  maxPixels=10_000_000, tileScale=4)
    included = valid.And(inside)
    support = int(included.unmask(0).reduceRegion(
        ee.Reducer.sum().unweighted(), **reduce
    ).getInfo().get("class_id", 0))
    histogram = image.updateMask(included).reduceRegion(
        ee.Reducer.frequencyHistogram().unweighted(), **reduce
    ).getInfo().get("class_id", {})
    class_counts = {str(code): int(histogram.get(str(code), histogram.get(code, 0)))
                    for code in sorted(CLASS_CODES)}
    if support != int(row["valid_pixel_count"]):
        raise ValueError(f"{asset_id}: valid pixel support differs from the pre-export result")
    if class_counts != json.loads(row["class_pixel_counts"]):
        raise ValueError(f"{asset_id}: per-class pixel counts differ from pre-export result")
    unexpected = {str(key) for key in histogram if str(key) not in {str(c) for c in CLASS_CODES} | {"null"}}
    if unexpected:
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
    grid, aoi_doc, projection, aoi, inside, region = _projection_and_aoi(shared, ee)
    manifest_path = OUTPUT_DIR / "manifest.csv"
    tasks_path = OUTPUT_DIR / "tasks.json"
    fields, manifest = _read_csv(manifest_path)
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    if "quality_gate" not in fields:
        fields.append("quality_gate")
    if not manifest:
        manifest = _recover_manifest(ee, fields, tasks)
    states = _poll(ee, tasks, poll_interval)

    expected_samples = json.loads((OUTPUT_DIR / "expected_samples.json").read_text(encoding="utf-8"))
    destination = json.loads((OUTPUT_DIR / "drive_destination.json").read_text(encoding="utf-8"))
    drive = build("drive", "v3", credentials=ee.data.get_persistent_credentials(), cache_discovery=False)
    assets, drives = [], []
    for row, task in zip(manifest, tasks):
        assets.append(_validate_asset(ee, row, expected_samples, grid, projection, aoi, inside, region))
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
