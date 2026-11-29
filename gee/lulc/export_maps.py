#!/usr/bin/env python3
"""Train and export the versioned Parth LULC release to EE Assets and Drive."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import ee
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gee.lulc.contracts import (
    BAND_NAMES, RELEASE_VERSION, SUPERSEDES_LULC_RELEASE, build_composite, load_shared_contract,
    sensor_for_year, validate_feature_frame, validate_release_identity,
    validate_shared_scene_inventory,
)

PROJECT_ID = "gis-landcover-bengaluru-515517"
OUTPUT_DIR = ROOT / "results" / "lulc" / "release" / RELEASE_VERSION
LABELS_CSV = ROOT / "labels" / "labels.csv"
GRID_PATH = ROOT / "config" / "grid.json"
AOI_PATH = ROOT / "config" / "aoi.geojson"
DRIVE_FOLDER = "GIS_LULC_ALIGNED_V4"
CLASS_CODES = (1, 2, 3, 4)
MASK_RULE = ("QA_PIXEL fill/dilated/cirrus where defined/cloud/shadow/snow plus shared six-band joint "
             "optical QA_RADSAT, source masks and positive SR DN; L5 dropped-pixel and L8/9 "
             "terrain-occlusion flags; preserve QA water flag")


def _sample_training(ee, image, labels, projection):
    features = [ee.Feature(
        ee.Geometry.Point([row.lon, row.lat]),
        {"class_id": int(row.class_id), "point_id": str(row.point_id),
         "block_id": str(row.block_id)},
    ) for row in labels.itertuples()]
    sampled = image.sampleRegions(
        collection=ee.FeatureCollection(features),
        properties=["class_id", "point_id", "block_id"],
        projection=projection, geometries=False,
    )
    values = sampled.getInfo().get("features", [])
    rows = [item.get("properties", {}) for item in values]
    frame = pd.DataFrame(rows)
    validate_feature_frame(frame, expected_rows=len(frame), require_support=True)
    if "class_id" not in frame or frame["class_id"].nunique() < 2:
        raise ValueError("zero valid support: fewer than two training classes survived the imagery mask")
    if not frame["class_id"].isin(CLASS_CODES).all():
        raise ValueError("invalid training class code; expected 1, 2, 3, or 4")
    return sampled, frame


def _classify(ee, image, labels, projection):
    samples, frame = _sample_training(ee, image, labels, projection)
    # Match the frozen scikit-learn pipeline (StandardScaler + RBF SVC,
    # C=1, gamma="scale"). Earth Engine's libsvm accepts a numeric gamma,
    # so compute the same value from the standardized final training matrix.
    scaler = StandardScaler().fit(frame[list(BAND_NAMES)].to_numpy(dtype=float))
    x_scaled = scaler.transform(frame[list(BAND_NAMES)].to_numpy(dtype=float))
    variance = float(np.var(x_scaled))
    gamma = 1.0 / (len(BAND_NAMES) * variance) if variance > 0 else 1.0
    scaled_rows = []
    for values, class_id in zip(x_scaled, frame["class_id"].astype(int)):
        props = {name: float(value) for name, value in zip(BAND_NAMES, values)}
        props["class_id"] = int(class_id)
        scaled_rows.append(ee.Feature(None, props))
    scaled_samples = ee.FeatureCollection(scaled_rows)
    classifier = ee.Classifier.libsvm(
        decisionProcedure="Voting", svmType="C_SVC", kernelType="RBF",
        gamma=gamma, cost=1.0,
    ).train(features=scaled_samples, classProperty="class_id", inputProperties=list(BAND_NAMES))
    mean_image = ee.Image.constant([float(value) for value in scaler.mean_]).rename(list(BAND_NAMES))
    scale_image = ee.Image.constant([float(value) for value in scaler.scale_]).rename(list(BAND_NAMES))
    scaled_image = image.subtract(mean_image).divide(scale_image).rename(list(BAND_NAMES))
    valid = image.mask().reduce(ee.Reducer.min())
    classified = scaled_image.classify(classifier).rename("class_id").updateMask(valid)
    model = {
        "implementation": "Earth Engine libsvm C_SVC RBF",
        "training_pipeline": "scikit-learn StandardScaler + SVC(kernel=rbf,C=1,gamma=scale)",
        "decision_procedure": "Voting", "cost": 1.0, "gamma": gamma,
        "scaler_mean": dict(zip(BAND_NAMES, map(float, scaler.mean_))),
        "scaler_scale": dict(zip(BAND_NAMES, map(float, scaler.scale_))),
        "valid_training_rows": int(len(frame)),
    }
    return classified, valid, frame, model


def _aoi_center_mask(ee, aoi_doc, projection):
    """Inclusive geographic pixel-center mask for the fixed rectangular AOI."""
    geometry = aoi_doc["features"][0]["geometry"]
    if geometry.get("type") != "Polygon" or len(geometry.get("coordinates", [])) != 1:
        raise ValueError("LULC center counting requires the confirmed single-ring rectangular AOI")
    ring = geometry["coordinates"][0]
    corners = {(float(point[0]), float(point[1])) for point in ring[:-1]}
    if len(ring) != 5 or len(corners) != 4 or ring[0] != ring[-1]:
        raise ValueError("LULC center counting requires the confirmed axis-aligned rectangular AOI")
    xs, ys = zip(*corners)
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    return (lonlat.select("longitude").gte(min(xs))
            .And(lonlat.select("longitude").lte(max(xs)))
            .And(lonlat.select("latitude").gte(min(ys)))
            .And(lonlat.select("latitude").lte(max(ys))).rename("inside_aoi"))


def _pixel_counts(ee, image, valid, inside_aoi, region, grid):
    kwargs = dict(
        geometry=region, crs=grid["crs"], crsTransform=grid["transform"],
        maxPixels=10_000_000, tileScale=4,
    )
    included = valid.gt(0).And(inside_aoi)
    valid_count = included.unmask(0).reduceRegion(
        reducer=ee.Reducer.sum().unweighted(), **kwargs
    ).getInfo()
    histogram = image.updateMask(included).reduceRegion(
        reducer=ee.Reducer.frequencyHistogram().unweighted(), **kwargs
    ).getInfo().get("class_id", {})
    counts = {str(code): int(histogram.get(str(code), histogram.get(code, 0))) for code in CLASS_CODES}
    support = int(next(iter(valid_count.values()), 0) or 0)
    if support <= 0:
        raise ValueError("zero valid pixel support in classification output")
    if sum(counts.values()) != support:
        raise ValueError(f"classification support does not reconcile: support={support}, class_counts={counts}")
    return support, counts


def _matched_counts(ee, image, valid, inside_aoi, region, grid):
    kwargs = dict(
        geometry=region, crs=grid["crs"], crsTransform=grid["transform"],
        maxPixels=10_000_000, tileScale=4,
    )
    included = valid.gt(0).And(inside_aoi)
    valid_centers = included.unmask(0)
    support = valid_centers.reduceRegion(
        ee.Reducer.sum().unweighted(), **kwargs
    ).getInfo()
    histogram = image.updateMask(included).reduceRegion(
        ee.Reducer.frequencyHistogram().unweighted(), **kwargs
    ).getInfo().get("class_id", {})
    count = int(next(iter(support.values()), 0) or 0)
    if count <= 0:
        raise ValueError("zero common valid pixel support")
    return count, {
        str(code): int(histogram.get(str(code), histogram.get(code, 0)))
        for code in CLASS_CODES
    }


def _count_true(ee, image, region, grid):
    result = image.unmask(0).reduceRegion(
        reducer=ee.Reducer.sum().unweighted(), geometry=region,
        crs=grid["crs"], crsTransform=grid["transform"],
        maxPixels=10_000_000, tileScale=4,
    ).getInfo()
    return int(next(iter(result.values())) or 0)


def _verify_drive_destination(ee):
    from googleapiclient.discovery import build

    service = build("drive", "v3", credentials=ee.data.get_persistent_credentials(),
                    cache_discovery=False)
    query = (f"name = '{DRIVE_FOLDER}' and mimeType = "
             "'application/vnd.google-apps.folder' and trashed = false")
    result = service.files().list(
        q=query, spaces="drive", pageSize=100,
        fields="files(id,name,capabilities(canAddChildren))",
    ).execute()
    folders = result.get("files", [])
    if len(folders) != 1:
        raise RuntimeError(f"Expected one Drive folder named {DRIVE_FOLDER}; found {len(folders)}")
    if not folders[0].get("capabilities", {}).get("canAddChildren"):
        raise PermissionError(f"Drive folder is not writable: {DRIVE_FOLDER}")
    return {"folder_name": DRIVE_FOLDER, "folder_id": folders[0]["id"],
            "can_add_children": True}


def _update_parth_manifest(rows, eligible_pixels):
    path = ROOT / "manifests" / "parth.csv"
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        old_fields = list(reader.fieldnames or [])
        existing = list(reader)
    extra_fields = [
        "release_id", "variant", "model_family", "sensors", "scene_ids", "scene_dates",
        "supersedes_release_id",
        "scene_count_by_sensor", "scene_inventory",
        "start_inclusive", "end_exclusive", "processing_level", "band_mapping",
        "mask_rule", "source_release_id", "shared_grid_release_id", "shared_source_reconciliation",
        "valid_pixel_count",
        "class_pixel_counts", "class_fractions_valid_support", "class_area_m2",
        "common_valid_pixel_count", "quality_gate",
    ]
    fields = old_fields + [field for field in extra_fields if field not in old_fields]
    if any(row.get("release_id") == RELEASE_VERSION for row in existing):
        raise RuntimeError(f"Parth manifest already contains {RELEASE_VERSION}; refusing duplicate append")
    appended = []
    for row in rows:
        year = int(row["year"])
        appended.append({
            "product": "lulc", "year": year, "scope": "final", "version": RELEASE_VERSION,
            "grid_id": "DAYAL_32643_30M_BBOX_V1", "crs": "EPSG:32643",
            "band_order": "class_id:1=built-up,2=vegetation,3=agriculture/barren,4=water",
            "units": "class code", "nodata": 0,
            "valid_fraction": (int(row["valid_pixel_count"]) / eligible_pixels) if eligible_pixels else "",
            "asset_uri": row["asset_uri"], "file_uri": row["drive_uri"],
            "relative_path": "", "commit": row["commit"],
            "drive_task_id": row["drive_task_id"], "asset_task_id": row["asset_task_id"],
            "status": row["status"], "release_id": RELEASE_VERSION,
            "supersedes_release_id": SUPERSEDES_LULC_RELEASE,
            "variant": row["variant"], "model_family": row["model_family"], "sensors": row["sensors"],
            "scene_ids": row["scene_ids"], "scene_dates": row["scene_dates"],
            "scene_count_by_sensor": row["scene_count_by_sensor"],
            "scene_inventory": row["scene_inventory"],
            "start_inclusive": row["start_inclusive"], "end_exclusive": row["end_exclusive"],
            "processing_level": row["processing_level"], "band_mapping": row["band_mapping"],
            "mask_rule": row["mask_rule"], "source_release_id": row["source_release_id"],
            "shared_grid_release_id": row["shared_grid_release_id"],
            "shared_source_reconciliation": row.get("shared_source_reconciliation", "{}"),
            "valid_pixel_count": row["valid_pixel_count"],
            "class_pixel_counts": row["class_pixel_counts"],
            "class_fractions_valid_support": row["class_fractions_valid_support"],
            "class_area_m2": row["class_area_m2"],
            "common_valid_pixel_count": row.get("common_valid_pixel_count", ""),
            "quality_gate": "pending_export_reopen_and_independent_reference",
        })
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(existing + appended)


def _persist_export_state(manifest_path, fields, rows, tasks):
    with manifest_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (OUTPUT_DIR / "tasks.json").write_text(
        json.dumps(tasks, indent=2) + "\n", encoding="utf-8"
    )


def _area_delta(primary, sensitivity):
    result = {}
    for cls in CLASS_CODES:
        base = primary["class_pixel_counts"].get(str(cls), 0)
        alt = sensitivity["class_pixel_counts"].get(str(cls), 0)
        result[str(cls)] = {
            "primary_pixels": base, "sensitivity_pixels": alt,
            "pixel_delta": alt - base, "area_delta_m2": (alt - base) * 900,
            "area_delta_percent_of_primary": (100 * (alt - base) / base) if base else None,
        }
    return result


def main():
    validate_release_identity(RELEASE_VERSION)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ee.Initialize(project=PROJECT_ID)
    if (OUTPUT_DIR / "manifest.csv").exists() or (OUTPUT_DIR / "tasks.json").exists():
        raise RuntimeError(f"Release records already exist in {OUTPUT_DIR}; inspect and verify instead of resubmitting")
    drive_destination = _verify_drive_destination(ee)
    shared = load_shared_contract(ROOT)
    (OUTPUT_DIR / "shared_input_contract.json").write_text(
        json.dumps(shared, indent=2) + "\n", encoding="utf-8"
    )
    (OUTPUT_DIR / "drive_destination.json").write_text(
        json.dumps(drive_destination, indent=2) + "\n", encoding="utf-8"
    )
    grid_doc = json.loads(GRID_PATH.read_text(encoding="utf-8"))
    aoi_doc = json.loads(AOI_PATH.read_text(encoding="utf-8"))
    grid = {
        "grid_id": grid_doc["grid_id"], "crs": grid_doc["crs"],
        "transform": grid_doc["transform"], "bounds": grid_doc["bounds"],
        "width": grid_doc["width"], "height": grid_doc["height"],
        "aoi_version": grid_doc.get("aoi_version"),
    }
    projection = ee.Projection(grid["crs"], grid["transform"])
    aoi = ee.Geometry(aoi_doc["features"][0]["geometry"], None, False)
    # Export the complete affine grid footprint. Insetting this region by even
    # one metre drops the outermost pixel row and column at 30 m resolution.
    region = ee.Geometry.Rectangle(grid["bounds"], grid["crs"], False)
    inside_aoi = _aoi_center_mask(ee, aoi_doc, projection)
    eligible_pixels = _count_true(ee, inside_aoi, region, grid)
    labels = pd.read_csv(LABELS_CSV)
    if set(labels["year"].unique()) != {2005, 2010, 2015, 2020, 2025}:
        raise ValueError("labels do not contain exactly the five agreed target years")
    if not labels["class_id"].isin(CLASS_CODES).all():
        raise ValueError("labels contain unsupported class codes")
    selection_path = OUTPUT_DIR / "model_selection.txt"
    if not selection_path.exists():
        raise RuntimeError("Run ee_extract_and_train.py first; selected model is not frozen")
    selected_model = next((line.split(":", 1)[1].strip()
                           for line in selection_path.read_text(encoding="utf-8").splitlines()
                           if line.startswith("Selected model family:")), None)
    if selected_model != "SVM":
        raise RuntimeError(
            f"Frozen model selection is {selected_model!r}; this versioned exporter implements the frozen SVM selection only"
        )

    # The new output folder is unique. Never overwrite an existing asset.
    asset_parent = f"projects/{PROJECT_ID}/assets/final/{RELEASE_VERSION}"
    try:
        ee.data.getAsset(asset_parent)
    except Exception:
        ee.data.createAsset({"type": "FOLDER"}, asset_parent)

    plans = []
    for year in (2005, 2010, 2015, 2020, 2025):
        variants = [("primary", sensor_for_year(year))]
        if year == 2025:
            variants += [("l8_only", ("LC08",)), ("l9_only", ("LC09",))]
        year_labels = labels[labels["year"] == year].copy()
        if year_labels.empty:
            raise ValueError(f"zero training support for year {year}")
        for variant, sensors in variants:
            image, provenance = build_composite(ee, aoi, year, sensors=sensors, grid=grid)
            provenance["shared_source_reconciliation"] = validate_shared_scene_inventory(
                provenance, shared, year, sensors
            )
            classified, valid, samples, model_provenance = _classify(ee, image, year_labels, projection)
            valid_pixels, class_pixels = _pixel_counts(ee, classified, valid, inside_aoi, region, grid)
            provenance.update({
                "model_provenance": model_provenance,
                "shared_grid_release_id": shared["source_manifest_release_ids"].get(
                    str(year) if variant == "primary" else f"{year}_{variant}", {}
                ),
                "shared_grid_id": shared["grid_id"],
                "label_rows": int(len(year_labels)),
                "valid_training_rows": int(len(samples)),
                "training_class_support": {str(k): int(v) for k, v in samples["class_id"].value_counts().items()},
                "valid_pixel_count": valid_pixels,
                "class_pixel_counts": class_pixels,
                "class_fractions_valid_support": {
                    key: (value / valid_pixels if valid_pixels else None)
                    for key, value in class_pixels.items()
                },
                "class_area_m2": {key: value * 900 for key, value in class_pixels.items()},
                "status": "export_submitted",
            })
            suffix = "_2025_" + variant if year == 2025 else f"_{year}"
            description = f"{RELEASE_VERSION}_lulc{suffix}"
            asset_id = f"{asset_parent}/lulc{suffix}"
            try:
                ee.data.getAsset(asset_id)
                raise RuntimeError(f"Refusing to overwrite existing release asset: {asset_id}")
            except ee.EEException as exc:
                if "not found" not in str(exc).lower() and "does not exist" not in str(exc).lower():
                    raise
            # Expand masked AOI data to the full grid footprint before export;
            # otherwise EE infers a raster one pixel shorter on clipped edges.
            tagged = classified.byte().unmask(0, False).set({
                "release_id": RELEASE_VERSION, "year": year, "model_family": selected_model,
                "supersedes_release_id": SUPERSEDES_LULC_RELEASE,
                "model_parameters_json": json.dumps(model_provenance, sort_keys=True),
                "variant": variant, "sensors_json": json.dumps(sensors),
                "start_inclusive": provenance["start_inclusive"],
                "end_exclusive": provenance["end_exclusive"],
                "processing_level": "L2SP", "scene_count": provenance["scene_count"],
                "scene_count_by_sensor_json": json.dumps(provenance["scene_count_by_sensor"], sort_keys=True),
                "scene_inventory_json": json.dumps(provenance["scenes"], sort_keys=True),
                "shared_source_reconciliation_json": json.dumps(
                    provenance["shared_source_reconciliation"], sort_keys=True
                ),
                "band_mapping_json": json.dumps(provenance["band_mapping"], sort_keys=True),
                "mask_rule": MASK_RULE,
                "scene_ids_json": json.dumps(provenance["scene_ids"]),
                "scene_dates_json": json.dumps(provenance["scene_dates"]),
                "grid_id": grid["grid_id"], "crs": grid["crs"],
                "aoi_version": grid["aoi_version"],
                "transform_json": json.dumps(grid["transform"]),
                "width": grid["width"], "height": grid["height"], "nodata": 0,
                "class_codes": "0=nodata,1=built-up,2=vegetation,3=agriculture/barren,4=water",
                "source_release_id": provenance["source_release_id"],
                "shared_grid_release_id": json.dumps(provenance["shared_grid_release_id"], sort_keys=True),
                "valid_pixel_count": provenance["valid_pixel_count"],
                "class_pixel_counts_json": json.dumps(provenance["class_pixel_counts"], sort_keys=True),
                "class_fractions_valid_support_json": json.dumps(
                    provenance["class_fractions_valid_support"], sort_keys=True
                ),
                "qa_pixel_excluded_bits_json": json.dumps(provenance["qa_pixel_excluded_bits"], sort_keys=True),
                "qa_radsat_used_bits_json": json.dumps(provenance["qa_radsat_used_bits"], sort_keys=True),
                "qa_radsat_invalid_flag_bits_json": json.dumps(
                    provenance["qa_radsat_invalid_flag_bits"], sort_keys=True
                ),
                "sr_scale": provenance["scale"], "sr_offset": provenance["offset"],
            })
            plans.append((year, variant, description, asset_id, tagged, provenance, classified, valid))

    # Sensor sensitivity is compared only on the 80%-coverage-independent
    # common valid pixels (here, the strict intersection of all three 2025 maps).
    sensitivity_report = None
    classifications = {
        plan[1]: (plan[6], plan[7])
        for plan in plans if plan[0] == 2025
    }
    common = classifications["primary"][1].And(classifications["l8_only"][1]).And(
        classifications["l9_only"][1]
    )
    common_support, matched_class_counts = {}, {}
    for variant, (classified, _) in classifications.items():
        count, hist = _matched_counts(ee, classified, common, inside_aoi, region, grid)
        common_support[variant] = count
        matched_class_counts[variant] = hist
        stored = next(plan[5] for plan in plans if plan[0] == 2025 and plan[1] == variant)
        stored["common_valid_pixel_count"] = count
        stored["class_pixel_counts_common"] = hist
        stored["class_fractions_common_support"] = {
            key: (value / count if count else None) for key, value in hist.items()
        }
    for index, plan in enumerate(plans):
        if plan[0] == 2025:
            provenance = plan[5]
            tagged = plan[4].set({
                "common_valid_pixel_count": provenance["common_valid_pixel_count"],
                "class_pixel_counts_common_json": json.dumps(
                    provenance["class_pixel_counts_common"], sort_keys=True
                ),
                "class_fractions_common_support_json": json.dumps(
                    provenance["class_fractions_common_support"], sort_keys=True
                ),
            })
            plans[index] = (*plan[:4], tagged, *plan[5:])
    disagreement = {}
    for left, right in (("primary", "l8_only"), ("primary", "l9_only"), ("l8_only", "l9_only")):
        different = classifications[left][0].neq(classifications[right][0]).updateMask(common)
        disagreement[f"{left}_vs_{right}"] = _count_true(ee, different.And(inside_aoi), region, grid)
    sensitivity_report = {
        "year": 2025, "primary_sensors": ["LC08", "LC09"],
        "sensitivity_sensors": {"l8_only": ["LC08"], "l9_only": ["LC09"]},
        "window": ["2025-01-01", "2025-05-01"],
        "eligible_aoi_pixel_centers": eligible_pixels,
        "common_valid_pixel_count": common_support,
        "joint_coverage_fraction": (next(iter(common_support.values())) / eligible_pixels
                                     if eligible_pixels else None),
        "coverage_rule_checks": {
            str(threshold): bool(eligible_pixels and
                                 next(iter(common_support.values())) / eligible_pixels >= threshold)
            for threshold in (0.5, 0.8, 0.9)
        },
        "class_pixel_counts_on_common_support": matched_class_counts,
        "class_fraction_on_common_support": {
            variant: {key: (value / common_support[variant]
                            if common_support[variant] else None)
                      for key, value in counts.items()}
            for variant, counts in matched_class_counts.items()
        },
        "class_area_delta_m2_on_common_support": {
            variant: {key: (matched_class_counts[variant][key] -
                            matched_class_counts["primary"][key]) * 900
                      for key in map(str, CLASS_CODES)}
            for variant in ("l8_only", "l9_only")
        },
        "class_area_delta_percent_of_primary_on_common_support": {
            variant: {key: (100 * (matched_class_counts[variant][key] -
                                   matched_class_counts["primary"][key]) /
                              matched_class_counts["primary"][key])
                      if matched_class_counts["primary"][key] else None
                      for key in map(str, CLASS_CODES)}
            for variant in ("l8_only", "l9_only")
        },
        "different_class_pixels_on_common_support": disagreement,
    }
    (OUTPUT_DIR / "sensitivity_2025.json").write_text(
        json.dumps(sensitivity_report, indent=2) + "\n", encoding="utf-8"
    )

    expected_samples = {}
    for year, variant, description, asset_id, tagged, provenance, classified, valid in plans:
        year_labels = labels[labels["year"] == year].sort_values("point_id")
        selected = []
        for cls in CLASS_CODES:
            match = year_labels[year_labels["class_id"] == cls]
            if not match.empty:
                selected.append(match.iloc[0])
        selected_ids = {row["point_id"] for row in selected}
        for _, row in year_labels.iterrows():
            if row["point_id"] not in selected_ids and len(selected) < 8:
                selected.append(row)
                selected_ids.add(row["point_id"])
        sample_features = [ee.Feature(
            ee.Geometry.Point([float(row["lon"]), float(row["lat"])]),
            {"point_id": str(row["point_id"])},
        ) for row in selected]
        sample_rows = classified.unmask(0, False).sampleRegions(
            collection=ee.FeatureCollection(sample_features),
            properties=["point_id"], projection=projection, geometries=False,
        ).getInfo().get("features", [])
        point_coords = {str(row["point_id"]): {"lon": float(row["lon"]), "lat": float(row["lat"])}
                        for row in selected}
        sampled_values = [{
            "point_id": item["properties"]["point_id"],
            **point_coords[item["properties"]["point_id"]],
            "class_id": int(item["properties"]["class_id"]),
        } for item in sample_rows]
        if len(sampled_values) != len(selected):
            raise RuntimeError(f"Expected {len(selected)} pre-export samples, received {len(sampled_values)}")
        expected_samples[asset_id] = {
            "year": year, "variant": variant,
            "samples": sampled_values,
        }
    (OUTPUT_DIR / "expected_samples.json").write_text(
        json.dumps(expected_samples, indent=2) + "\n", encoding="utf-8"
    )

    # Endpoint area change uses the same valid pixels in 2020 and 2025.
    endpoint = {plan[0]: plan for plan in plans if plan[1] == "primary" and plan[0] in (2020, 2025)}
    common_2020_2025 = endpoint[2020][7].And(endpoint[2025][7])
    common_period_support, endpoint_classes = {}, {}
    for year in (2020, 2025):
        classified = endpoint[year][6]
        count, counts = _matched_counts(ee, classified, common_2020_2025, inside_aoi, region, grid)
        common_period_support[str(year)] = count
        endpoint_classes[str(year)] = counts
        endpoint[year][5]["common_period_valid_pixel_count"] = count
        endpoint[year][5]["class_pixel_counts_common_period"] = counts
    period_count = common_period_support["2020"]
    built_2020 = endpoint_classes["2020"]["1"]
    built_2025 = endpoint_classes["2025"]["1"]
    built_delta = built_2025 - built_2020
    period_comparison = {
        "source_release_id": RELEASE_VERSION,
        "years": [2020, 2025],
        "support_rule": "class > 0 in both primary endpoint maps and AOI pixel center inside confirmed boundary",
        "eligible_aoi_pixel_centers": eligible_pixels,
        "common_valid_pixel_count": period_count,
        "joint_coverage_fraction": period_count / eligible_pixels if eligible_pixels else None,
        "coverage_rule_checks": {
            str(threshold): bool(eligible_pixels and period_count / eligible_pixels >= threshold)
            for threshold in (0.5, 0.8, 0.9)
        },
        "class_pixel_counts_common_support": endpoint_classes,
        "class_area_m2_common_support": {
            year: {cls: count * 900 for cls, count in counts.items()}
            for year, counts in endpoint_classes.items()
        },
        "class_fractions_common_support": {
            year: {cls: (count / period_count if period_count else None)
                   for cls, count in counts.items()}
            for year, counts in endpoint_classes.items()
        },
        "built_up_change": {
            "pixels_2020": built_2020, "pixels_2025": built_2025,
            "pixel_delta": built_delta, "area_delta_m2": built_delta * 900,
            "percent_change_vs_2020": 100 * built_delta / built_2020 if built_2020 else None,
            "denominator_pixel_count": period_count,
            "denominator_area_m2": period_count * 900,
        },
    }
    (OUTPUT_DIR / "period_comparison_2020_2025.json").write_text(
        json.dumps(period_comparison, indent=2) + "\n", encoding="utf-8"
    )
    pd.DataFrame([{
        "rule": "built_up_area_change_2020_2025",
        "observed_value": json.dumps(period_comparison["built_up_change"], sort_keys=True),
        "denominator": period_count, "source_release_id": RELEASE_VERSION,
        "status": "unreviewed", "reference_status": "insufficient_reference",
    }]).to_csv(OUTPUT_DIR / "new_release_anomaly_flags.csv", index=False)

    # Record every planned result before submission so a partial start can be resumed safely.
    manifest_path = OUTPUT_DIR / "manifest.csv"
    fields = ["release_id", "supersedes_release_id", "year", "variant", "model_family", "sensors", "scene_count", "scene_count_by_sensor",
              "scene_inventory", "scene_ids", "scene_dates",
              "shared_source_reconciliation",
              "start_inclusive", "end_exclusive", "processing_level", "band_mapping",
              "qa_pixel_excluded_bits", "qa_radsat_used_bits", "scale", "offset", "mask_rule",
              "qa_radsat_invalid_flag_bits",
              "model_parameters",
              "source_release_id", "shared_grid_release_id", "grid_id", "crs", "transform", "width", "height", "nodata",
              "label_rows", "valid_training_rows", "training_class_support", "valid_pixel_count",
              "class_pixel_counts", "class_fractions_valid_support", "class_area_m2",
              "class_pixel_counts_common", "class_fractions_common_support",
              "eligible_aoi_pixel_centers", "valid_fraction", "common_valid_pixel_count", "quality_gate", "asset_uri",
              "drive_uri", "asset_task_id", "drive_task_id", "status", "commit"]
    rows = []
    for year, variant, description, asset_id, tagged, provenance, *_ in plans:
        row = {
            "release_id": RELEASE_VERSION, "year": year, "variant": variant, "model_family": selected_model,
            "supersedes_release_id": SUPERSEDES_LULC_RELEASE,
            "sensors": json.dumps(provenance["sensors"]),
            "scene_count": provenance["scene_count"],
            "scene_count_by_sensor": json.dumps(provenance["scene_count_by_sensor"], sort_keys=True),
            "scene_inventory": json.dumps(provenance["scenes"], sort_keys=True),
            "shared_source_reconciliation": json.dumps(
                provenance["shared_source_reconciliation"], sort_keys=True
            ),
            "scene_ids": json.dumps(provenance["scene_ids"]),
            "scene_dates": json.dumps(provenance["scene_dates"]),
            "start_inclusive": provenance["start_inclusive"],
            "end_exclusive": provenance["end_exclusive"],
            "processing_level": provenance["processing_level"],
            "band_mapping": json.dumps(provenance["band_mapping"], sort_keys=True),
            "qa_pixel_excluded_bits": json.dumps(provenance["qa_pixel_excluded_bits"], sort_keys=True),
            "qa_radsat_used_bits": json.dumps(provenance["qa_radsat_used_bits"], sort_keys=True),
            "qa_radsat_invalid_flag_bits": json.dumps(provenance["qa_radsat_invalid_flag_bits"], sort_keys=True),
            "scale": provenance["scale"], "offset": provenance["offset"],
            "mask_rule": MASK_RULE,
            "model_parameters": json.dumps(provenance["model_provenance"], sort_keys=True),
            "source_release_id": provenance["source_release_id"],
            "shared_grid_release_id": json.dumps(provenance["shared_grid_release_id"], sort_keys=True),
            "grid_id": grid["grid_id"], "crs": grid["crs"],
            "transform": json.dumps(grid["transform"]), "width": grid["width"],
            "height": grid["height"], "nodata": 0,
            "label_rows": provenance["label_rows"],
            "valid_training_rows": provenance["valid_training_rows"],
            "training_class_support": json.dumps(provenance["training_class_support"], sort_keys=True),
            "valid_pixel_count": provenance["valid_pixel_count"],
            "class_pixel_counts": json.dumps(provenance["class_pixel_counts"], sort_keys=True),
            "class_fractions_valid_support": json.dumps(provenance["class_fractions_valid_support"], sort_keys=True),
            "class_area_m2": json.dumps(provenance["class_area_m2"], sort_keys=True),
            "class_pixel_counts_common": json.dumps(provenance.get("class_pixel_counts_common", {}), sort_keys=True),
            "class_fractions_common_support": json.dumps(provenance.get("class_fractions_common_support", {}), sort_keys=True),
            "eligible_aoi_pixel_centers": eligible_pixels,
            "valid_fraction": provenance["valid_pixel_count"] / eligible_pixels if eligible_pixels else "",
            "common_valid_pixel_count": provenance.get("common_valid_pixel_count", ""),
            "quality_gate": "pending_export_reopen_and_independent_reference",
            "asset_uri": asset_id, "drive_uri": "", "asset_task_id": "",
            "drive_task_id": "", "status": "planned", "commit": "",
        }
        rows.append(row)
    _persist_export_state(manifest_path, fields, rows, [])

    region = ee.Geometry.Rectangle(
        [grid["bounds"][0] + 1, grid["bounds"][1] + 1,
         grid["bounds"][2] - 1, grid["bounds"][3] - 1], grid["crs"], False
    )
    commit = __import__("subprocess").check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    tasks = []
    for index, plan in enumerate(plans):
        year, variant, description, asset_id, tagged, provenance, *_ = plan
        asset_task = ee.batch.Export.image.toAsset(
            image=tagged, description=description + "_asset", assetId=asset_id,
            pyramidingPolicy={".default": "mode"}, region=region,
            crs=grid["crs"], crsTransform=grid["transform"], maxPixels=10_000_000,
        )
        asset_task.start()
        task_record = {
            "year": year, "variant": variant, "asset_task_id": asset_task.id,
            "drive_task_id": "", "asset_uri": asset_id, "drive_uri": "",
            "status": "asset_submitted", "commit": commit,
        }
        tasks.append(task_record)
        rows[index].update({"asset_task_id": asset_task.id, "status": "asset_submitted", "commit": commit})
        _persist_export_state(manifest_path, fields, rows, tasks)
        drive_image = tagged.unmask(0, False)
        drive_task = ee.batch.Export.image.toDrive(
            image=drive_image, description=description + "_drive", folder=DRIVE_FOLDER,
            fileNamePrefix=description, region=region, crs=grid["crs"],
            crsTransform=grid["transform"], maxPixels=10_000_000,
            fileFormat="GeoTIFF", formatOptions={"noData": 0},
        )
        drive_task.start()
        task_record.update({"drive_task_id": drive_task.id,
                            "drive_uri": f"drive://{DRIVE_FOLDER}/{description}.tif",
                            "status": "export_submitted"})
        rows[index].update({
            "drive_uri": tasks[-1]["drive_uri"], "asset_task_id": asset_task.id,
            "drive_task_id": drive_task.id, "status": "export_submitted", "commit": commit,
        })
        _persist_export_state(manifest_path, fields, rows, tasks)
        print(f"SUBMITTED {year} {variant}: asset={asset_task.id} drive={drive_task.id}", flush=True)

    (OUTPUT_DIR / "shared_input_contract.json").write_text(
        json.dumps(shared, indent=2) + "\n", encoding="utf-8"
    )
    _update_parth_manifest(rows, eligible_pixels)
    print(f"Wrote {manifest_path}")


if __name__ == "__main__":
    main()
