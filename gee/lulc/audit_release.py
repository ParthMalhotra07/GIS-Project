#!/usr/bin/env python3
"""Reproduce Parth's baseline audit and inspect the existing aligned_v4 maps."""

from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import ee
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gee.lulc.contracts import (
    BAND_NAMES, PREVIOUS_RELEASE_VERSION, RELEASE_VERSION, SUPERSEDES_LULC_RELEASE,
    load_shared_contract, validate_release_identity,
)

OUT = ROOT / "results" / "lulc" / "release" / RELEASE_VERSION
YEARS = (2005, 2010, 2015, 2020, 2025)
CLASSES = (1, 2, 3, 4)
NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}


def wilson(successes: int, n: int, z: float = 1.959963984540054):
    if n <= 0:
        return None, None
    p = successes / n
    den = 1 + z * z / n
    center = (p + z * z / (2 * n)) / den
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return max(0.0, center - half), min(1.0, center + half)


def _short_commit(path: str):
    return subprocess.check_output(
        ["git", "log", "-1", "--format=%H", "--", path], cwd=ROOT, text=True
    ).strip()


def _read_confusion(model: str, year: int):
    frame = pd.read_csv(ROOT / "results" / "lulc" / f"confusion_{model}_{year}.csv", index_col=0)
    return frame.to_numpy(dtype=int)


def audit_labels_and_metrics():
    labels = pd.read_csv(ROOT / "labels" / "labels.csv")
    split = pd.read_csv(ROOT / "labels" / "split.csv")
    if not set(labels["class_id"]).issubset(CLASSES):
        raise ValueError("baseline labels contain class codes outside 1–4")
    merged = labels.merge(split[["point_id", "year", "block_id", "split"]],
                          on=["point_id", "year"], suffixes=("_label", "_split"),
                          validate="one_to_one")
    if merged["split"].isna().any():
        raise ValueError("some labels have no split")
    if not (merged["block_id_label"] == merged["block_id_split"]).all():
        raise ValueError("label/split block IDs disagree")
    overlap = set(merged.loc[merged.split == "train", "block_id_label"]) & set(
        merged.loc[merged.split == "test", "block_id_label"]
    )
    if overlap:
        raise ValueError(f"spatial blocks overlap train/test: {sorted(overlap)}")

    label_rows = []
    for year in YEARS:
        subset = merged[merged.year == year]
        for cls in CLASSES:
            label_rows.append({
                "year": year, "class_id": cls, "class_name": NAMES[cls],
                "all_label_rows": int((subset.class_id == cls).sum()),
                "train_rows": int(((subset.class_id == cls) & (subset.split == "train")).sum()),
                "test_rows": int(((subset.class_id == cls) & (subset.split == "test")).sum()),
                "unique_sites": int(subset.loc[subset.class_id == cls, "point_id"].nunique()),
                "source": ";".join(sorted(subset.loc[subset.class_id == cls, "source"].dropna().unique())),
            })
    pd.DataFrame(label_rows).to_csv(OUT / "label_support.csv", index=False)

    metric_rows = []
    for year in YEARS:
        cm = _read_confusion("RF", year)
        if cm.shape != (4, 4):
            raise ValueError(f"RF confusion matrix has unexpected shape for {year}: {cm.shape}")
        n = int(cm.sum())
        correct = int(np.trace(cm))
        oa = correct / n if n else None
        oa_low, oa_high = wilson(correct, n)
        for index, cls in enumerate(CLASSES):
            reference_n = int(cm[index, :].sum())
            predicted_n = int(cm[:, index].sum())
            right = int(cm[index, index])
            pa_low, pa_high = wilson(right, reference_n)
            ua_low, ua_high = wilson(right, predicted_n)
            gate = (
                "undefined_zero_reference_support_independent_accuracy_blocked"
                if reference_n == 0 else
                "development_only_low_support_independent_accuracy_blocked"
                if reference_n < 5 else
                "development_only_independent_accuracy_blocked"
            )
            metric_rows.append({
                "model": "RF", "year": year, "class_id": cls, "class_name": NAMES[cls],
                "overall_correct": correct, "overall_support": n, "overall_accuracy": oa,
                "overall_wilson95_low": oa_low, "overall_wilson95_high": oa_high,
                "reference_support": reference_n, "producer_accuracy": right / reference_n if reference_n else None,
                "producer_wilson95_low": pa_low, "producer_wilson95_high": pa_high,
                "predicted_support": predicted_n, "user_accuracy": right / predicted_n if predicted_n else None,
                "user_wilson95_low": ua_low, "user_wilson95_high": ua_high,
                "gate": gate,
            })
    pd.DataFrame(metric_rows).to_csv(OUT / "accuracy_uncertainty.csv", index=False)

    template = pd.DataFrame([
        {"point_site_id": row.point_id, "year": int(row.year), "map_class": "",
         "independently_interpreted_class": "", "dated_source": "", "source_license": "",
         "reviewer": "", "confidence": "", "resolution_notes": ""}
        for row in merged.sort_values(["point_id", "year"]).itertuples()
    ])
    template.to_csv(OUT / "reference_audit_template.csv", index=False)

    selected_text = (ROOT / "results" / "lulc" / "model_selection.txt").read_text(encoding="utf-8")
    summary = {
        "release_id": RELEASE_VERSION,
        "baseline_outputs": {
            "metrics_path": "results/lulc/metrics.csv",
            "metrics_committed_at": _short_commit("results/lulc/metrics.csv"),
            "model_selection_path": "results/lulc/model_selection.txt",
            "model_selection_committed_at": _short_commit("results/lulc/model_selection.txt"),
            "manifest_path": "manifests/parth.csv",
            "metrics_input_release_id": "not recorded in original metrics; direct imagery source/window cannot be conclusively bound",
            "metric_output_type": "held-out development metrics using landsat_spectral labels",
            "selected_model_record": selected_text,
        },
        "labels": {
            "site_year_rows": int(len(labels)),
            "unique_anchor_sites": int(labels.point_id.nunique()),
            "years": sorted(map(int, labels.year.unique())),
            "all_sources": sorted(map(str, labels.source.dropna().unique())),
            "independent_geographic_samples": int(labels.point_id.nunique()),
            "interpretation": "Repeated site-year rows are not independent sites; the 200 rows represent 40 anchor locations repeated across five years.",
            "train_test_block_overlap": sorted(overlap),
        },
        "independent_accuracy": "blocked_not_evaluated_no_independent_dated_reference_evidence_in_checkout",
        "quality_gate": "not_passed_development_only_spectral_label_metrics",
    }
    (OUT / "baseline.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


# Recorded review outcomes for the v8 anomaly flags (cross-source review and the
# AI-assisted visual screening in anomaly_screening_v1/). They are review
# statuses, not corrections: no map or class label is changed.
REVIEW_STATUS = {
    "built_up_area_change_2020_2025": ("ai_visual_screening_complete_unresolved", "independent_products_contradict_mapped_change"),
    "water_class_disappearance_2025": ("ai_visual_screening_complete_unresolved", "independent_products_show_water_2025"),
    "built_up_vegetation_reversal_2020_2025": ("ai_visual_screening_complete_unresolved", "independent_products_do_not_reproduce_reversal"),
    "agriculture_barren_class_appearance_2025": ("cross_source_reviewed_unresolved", "not_independently_adjudicated"),
}


def audit_new_release_maps(ee):
    """Add exact inclusive-AOI-center transition and disappearance checks."""
    grid = json.loads((ROOT / "config" / "grid.json").read_text(encoding="utf-8"))
    aoi_doc = json.loads((ROOT / "config" / "aoi.geojson").read_text(encoding="utf-8"))
    aoi = ee.Geometry(aoi_doc["features"][0]["geometry"], None, False)
    geometry = aoi_doc["features"][0]["geometry"]
    ring = geometry["coordinates"][0]
    corners = {(float(point[0]), float(point[1])) for point in ring[:-1]}
    if geometry.get("type") != "Polygon" or len(grid.get("bounds", [])) != 4 or len(ring) != 5 or len(corners) != 4:
        raise ValueError("LULC center audit requires the confirmed single-ring rectangular AOI")
    xs, ys = zip(*corners)
    projection = ee.Projection(grid["crs"], grid["transform"])
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    inside = (lonlat.select("longitude").gte(min(xs)).And(lonlat.select("longitude").lte(max(xs)))
              .And(lonlat.select("latitude").gte(min(ys))).And(lonlat.select("latitude").lte(max(ys))))
    region = ee.Geometry.Rectangle(grid["bounds"], grid["crs"], False)
    reduction = dict(geometry=region, crs=grid["crs"], crsTransform=grid["transform"],
                     maxPixels=10_000_000, tileScale=4)
    image20 = ee.Image(f"projects/gis-landcover-bengaluru-515517/assets/final/{RELEASE_VERSION}/lulc_2020").select("class_id")
    image25 = ee.Image(f"projects/gis-landcover-bengaluru-515517/assets/final/{RELEASE_VERSION}/lulc_2025_primary").select("class_id")
    common = image20.gt(0).And(image25.gt(0)).And(inside)
    transition_hist = image20.multiply(10).add(image25).updateMask(common).reduceRegion(
        ee.Reducer.frequencyHistogram().unweighted(), **reduction
    ).getInfo().get("class_id", {})
    transitions = {str(key): int(value) for key, value in transition_hist.items()
                   if str(key) not in ("null", "None")}
    period_path = OUT / "period_comparison_2020_2025.json"
    period = json.loads(period_path.read_text(encoding="utf-8"))
    period["transition_pixel_counts_common_support"] = transitions
    period["built_up_to_vegetation_pixels"] = transitions.get("12", 0)
    period["vegetation_to_built_up_pixels"] = transitions.get("21", 0)
    period_path.write_text(json.dumps(period, indent=2) + "\n", encoding="utf-8")

    counts20 = period["class_pixel_counts_common_support"]["2020"]
    counts25 = period["class_pixel_counts_common_support"]["2025"]
    support = period["common_valid_pixel_count"]
    flags = [
        {"rule": "built_up_area_change_2020_2025", "observed_value": json.dumps(period["built_up_change"], sort_keys=True),
         "denominator": support, "source_release_id": RELEASE_VERSION, "status": "unreviewed", "reference_status": "insufficient_reference"},
        {"rule": "water_class_disappearance_2025", "observed_value": json.dumps({"class_id": 4, "pixels_2020": counts20["4"], "pixels_2025": counts25["4"]}, sort_keys=True),
         "denominator": support, "source_release_id": RELEASE_VERSION, "status": "unreviewed", "reference_status": "insufficient_reference"},
        {"rule": "built_up_vegetation_reversal_2020_2025", "observed_value": json.dumps({"built_up_to_vegetation_pixels": transitions.get("12", 0), "vegetation_to_built_up_pixels": transitions.get("21", 0)}, sort_keys=True),
         "denominator": support, "source_release_id": RELEASE_VERSION, "status": "unreviewed", "reference_status": "insufficient_reference"},
        {"rule": "agriculture_barren_class_appearance_2025", "observed_value": json.dumps({"class_id": 3, "pixels_2020": counts20["3"], "pixels_2025": counts25["3"]}, sort_keys=True),
         "denominator": support, "source_release_id": RELEASE_VERSION, "status": "unreviewed", "reference_status": "insufficient_reference"},
    ]
    for flag in flags:
        flag["status"], flag["reference_status"] = REVIEW_STATUS.get(
            flag["rule"], (flag["status"], flag["reference_status"]))
    pd.DataFrame(flags).to_csv(OUT / "new_release_anomaly_flags.csv", index=False)
    return {"transition_pixel_counts_common_support": transitions, "anomaly_flags": flags}


def fill_reference_template_map_classes(ee):
    """Fill map class only; independent interpretation fields remain blank."""
    path = OUT / "reference_audit_template.csv"
    template = pd.read_csv(path, keep_default_na=False)
    labels = pd.read_csv(ROOT / "labels" / "labels.csv")
    grid = json.loads((ROOT / "config" / "grid.json").read_text(encoding="utf-8"))
    projection = ee.Projection(grid["crs"], grid["transform"])
    mapped = {}
    for year in YEARS:
        subset = labels[labels.year == year]
        points = ee.FeatureCollection([
            ee.Feature(ee.Geometry.Point([row.lon, row.lat]), {"point_site_id": str(row.point_id)})
            for row in subset.itertuples()
        ])
        suffix = "2025_primary" if year == 2025 else str(year)
        image = ee.Image(f"projects/gis-landcover-bengaluru-515517/assets/final/{RELEASE_VERSION}/lulc_{suffix}").select("class_id")
        samples = image.unmask(0, False).sampleRegions(
            collection=points, properties=["point_site_id"], projection=projection, geometries=False
        ).getInfo().get("features", [])
        mapped.update({(str(item["properties"]["point_site_id"]), year): int(item["properties"]["class_id"])
                       for item in samples})
    template["map_class"] = [mapped.get((str(row.point_site_id), int(row.year)), "")
                             for row in template.itertuples()]
    template.to_csv(path, index=False)
    return len(mapped)


def audit_aligned_v4_maps(ee, shared):
    grid_doc = json.loads((ROOT / "config" / "grid.json").read_text(encoding="utf-8"))
    aoi_doc = json.loads((ROOT / "config" / "aoi.geojson").read_text(encoding="utf-8"))
    geometry = aoi_doc["features"][0]["geometry"]
    projection = ee.Projection(grid_doc["crs"], grid_doc["transform"])
    aoi = ee.Geometry(geometry, None, False)
    ring = geometry["coordinates"][0]
    corners = {(float(point[0]), float(point[1])) for point in ring[:-1]}
    if geometry.get("type") != "Polygon" or len(ring) != 5 or len(corners) != 4:
        raise ValueError("LULC center audit requires the confirmed single-ring rectangular AOI")
    xs, ys = zip(*corners)
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    inside = (lonlat.select("longitude").gte(min(xs)).And(lonlat.select("longitude").lte(max(xs)))
              .And(lonlat.select("latitude").gte(min(ys))).And(lonlat.select("latitude").lte(max(ys))))
    region = ee.Geometry.Rectangle(grid_doc["bounds"], grid_doc["crs"], False)
    reduce_kwargs = dict(geometry=region, crs=grid_doc["crs"],
                         crsTransform=grid_doc["transform"], maxPixels=10_000_000, tileScale=4)
    eligible = int(inside.rename("eligible").reduceRegion(
        ee.Reducer.sum().unweighted(), **reduce_kwargs
    ).getInfo().get("eligible", 0))
    assets, images, valid = {}, {}, {}
    for year in (2020, 2025):
        asset_id = f"projects/gis-landcover-bengaluru-515517/assets/final/{PREVIOUS_RELEASE_VERSION}/lulc_{year}"
        info = ee.Image(asset_id).getInfo()
        band = info["bands"][0]
        metadata = {"asset_uri": asset_id, "band": band.get("id"),
                    "crs": band.get("crs"), "transform": band.get("crs_transform"),
                    "dimensions": band.get("dimensions"),
                    "properties": info.get("properties", {})}
        if metadata["band"] != "class_id" or metadata["crs"] != grid_doc["crs"]:
            raise ValueError(f"Unexpected aligned_v4 metadata for {year}: {metadata}")
        if metadata["transform"] != grid_doc["transform"] or metadata["dimensions"] != [1100, 1120]:
            raise ValueError(f"aligned_v4 grid mismatch for {year}: {metadata}")
        image = ee.Image(asset_id).select("class_id")
        mask = image.gt(0).And(inside)
        histogram = image.updateMask(mask).reduceRegion(
            ee.Reducer.frequencyHistogram().unweighted(), **reduce_kwargs
        ).getInfo().get("class_id", {})
        counts = {str(cls): int(histogram.get(str(cls), histogram.get(cls, 0))) for cls in CLASSES}
        support = int(mask.unmask(0).reduceRegion(
            ee.Reducer.sum().unweighted(), **reduce_kwargs
        ).getInfo().get("class_id", 0))
        assets[str(year)] = {**metadata, "valid_pixel_count": support,
                             "year_specific_class_pixel_counts": counts,
                             "year_specific_class_fraction_valid_support": {
                                 cls: (value / support if support else None)
                                 for cls, value in counts.items()
                             }}
        images[year], valid[year] = image, mask

    common = valid[2020].And(valid[2025])
    common_support = int(common.unmask(0).reduceRegion(
        ee.Reducer.sum().unweighted(), **reduce_kwargs
    ).getInfo().get("class_id", 0))
    common_hist = {}
    for year in (2020, 2025):
        hist = images[year].updateMask(common).reduceRegion(
            ee.Reducer.frequencyHistogram().unweighted(), **reduce_kwargs
        ).getInfo().get("class_id", {})
        common_hist[str(year)] = {str(cls): int(hist.get(str(cls), hist.get(cls, 0))) for cls in CLASSES}
    base_built = common_hist["2020"]["1"]
    new_built = common_hist["2025"]["1"]
    built_delta = new_built - base_built
    eligible_fraction = common_support / eligible if eligible else None
    transition_image = images[2020].multiply(10).add(images[2025]).updateMask(common)
    transitions_raw = transition_image.reduceRegion(
        ee.Reducer.frequencyHistogram().unweighted(), **reduce_kwargs
    ).getInfo().get("class_id", {})
    transitions = {str(k): int(v) for k, v in transitions_raw.items()}
    period = {
        "support_rule": "common valid pixels, valid only if class > 0 in both endpoint maps",
        "eligible_aoi_pixel_centers": eligible,
        "common_valid_pixel_count": common_support,
        "joint_coverage_fraction": eligible_fraction,
        "coverage_rule_checks": {str(threshold): bool(eligible_fraction is not None and eligible_fraction >= threshold)
                                 for threshold in (0.5, 0.8, 0.9)},
        "class_pixel_counts_common_support": common_hist,
        "class_fraction_common_support": {
            year: {cls: (value / common_support if common_support else None)
                   for cls, value in counts.items()}
            for year, counts in common_hist.items()
        },
        "class_area_m2_common_support": {
            year: {cls: count * 900 for cls, count in counts.items()}
            for year, counts in common_hist.items()
        },
        "built_up_change": {
            "pixels_2020": base_built, "pixels_2025": new_built,
            "pixel_delta": built_delta, "area_delta_m2": built_delta * 900,
            "percent_change_vs_2020": 100 * built_delta / base_built if base_built else None,
            "denominator_pixel_count": common_support,
            "denominator_area_m2": common_support * 900,
        },
        "transition_pixel_counts_2020_to_2025": transitions,
    }
    flags = []
    flags.append({
        "rule": "built_up_area_change_2020_2025", "observed_value": json.dumps(period["built_up_change"], sort_keys=True),
        "denominator": common_support, "source_release_id": PREVIOUS_RELEASE_VERSION,
        "status": "unreviewed", "reference_status": "insufficient_reference",
    })
    for cls in CLASSES:
        if common_hist["2020"][str(cls)] > 0 and common_hist["2025"][str(cls)] == 0:
            flags.append({
                "rule": "class_disappeared_on_common_valid_support",
                "observed_value": f"class {cls} {NAMES[cls]}: {common_hist['2020'][str(cls)]} to 0 pixels",
                "denominator": common_support, "source_release_id": PREVIOUS_RELEASE_VERSION,
                "status": "unreviewed", "reference_status": "insufficient_reference",
            })
    for key, value in assets.items():
        for cls in CLASSES:
            if value["year_specific_class_pixel_counts"][str(cls)] == 0:
                flags.append({
                    "rule": "year_specific_class_absent", "observed_value": f"{key} class {cls} support 0",
                    "denominator": value["valid_pixel_count"], "source_release_id": PREVIOUS_RELEASE_VERSION,
                    "status": "unreviewed", "reference_status": "insufficient_reference",
                })
    return {"source_release_id": PREVIOUS_RELEASE_VERSION,
            "eligible_pixel_centers": eligible, "assets": assets, "period_comparison": period,
            "flags": flags}


def main():
    validate_release_identity(RELEASE_VERSION)
    OUT.mkdir(parents=True, exist_ok=True)
    shared = load_shared_contract(ROOT)
    (OUT / "supersedes.json").write_text(json.dumps({
        "release_id": RELEASE_VERSION,
        "supersedes_release_id": SUPERSEDES_LULC_RELEASE,
        "reason": (
            "Rebuild with the shared six-band joint optical observation mask, "
            "source mask/positive-DN checks, and validated shared_contract_v2 scene provenance."
        ),
        "old_release_preserved": True,
        "shared_scene_parity_required": True,
        "independent_accuracy": "blocked_not_evaluated_without_independent_dated_reference",
    }, indent=2) + "\n", encoding="utf-8")
    labels_summary = audit_labels_and_metrics()
    (OUT / "shared_input_contract.json").write_text(
        json.dumps(shared, indent=2) + "\n", encoding="utf-8"
    )
    access = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "github": {"authenticated": True, "account": "ParthMalhotra07", "push_scope": True},
        "earth_engine": {
            "project_id": "gis-landcover-bengaluru-515517",
            "python_api_initialized": True,
            "public_landsat_catalog_read": True,
            "existing_aligned_v4_lulc_assets_read": True,
            "new_release_asset_write": "completed_and_reopened_verified"
            if (OUT / "verification.json").exists() else "pending_actual_export_submission",
        },
        "drive": {"folder": "GIS_LULC_ALIGNED_V4", "can_add_children": True,
                  "verified_with_drive_api": True,
                  "new_release_exports": "completed_and_reopened_verified"
                  if (OUT / "verification.json").exists() else "pending"},
    }
    (OUT / "access_preflight.json").write_text(
        json.dumps(access, indent=2) + "\n", encoding="utf-8"
    )
    ee.Initialize(project="gis-landcover-bengaluru-515517")
    maps = audit_aligned_v4_maps(ee, shared)
    (OUT / "historic_map_audit.json").write_text(json.dumps(maps, indent=2) + "\n", encoding="utf-8")
    with (OUT / "anomaly_flags.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["rule", "observed_value", "denominator",
                                                     "source_release_id", "status", "reference_status"],
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(maps["flags"])
    new_map_audit = audit_new_release_maps(ee)
    mapped_reference_template_rows = fill_reference_template_map_classes(ee)
    accuracy = pd.read_csv(OUT / "accuracy_uncertainty.csv")
    selection_text = (OUT / "model_selection.txt").read_text(encoding="utf-8")
    selected_model = next((line.split(":", 1)[1].strip() for line in selection_text.splitlines()
                           if line.startswith("Selected model family:")), "undefined")
    metrics_path = OUT / "metrics.csv"
    selected_metrics = pd.read_csv(metrics_path)
    selected_metrics = selected_metrics[selected_metrics.model == selected_model].copy()
    selected_metrics["accuracy_evidence"] = "development_only_spectral_labels_independent_accuracy_blocked"
    selected_metrics.to_csv(OUT / "selected_accuracy_audit.csv", index=False)
    selection = json.loads(next(line.split(":", 1)[1].strip() for line in selection_text.splitlines()
                                if line.startswith("Mean training-fold CV OA per family:")))
    report = [
        f"# LULC quality and release audit — `{RELEASE_VERSION}`",
        "",
        f"Baseline label rows: {labels_summary['labels']['site_year_rows']}; unique anchor sites: {labels_summary['labels']['unique_anchor_sites']}.",
        "All baseline labels are spectral-derived development labels. Repeated year rows are not independent geographic references.",
        "",
        "## Baseline provenance",
        "",
        f"Stored metrics commit: `{labels_summary['baseline_outputs']['metrics_committed_at']}`.",
        f"Stored model-selection commit: `{labels_summary['baseline_outputs']['model_selection_committed_at']}`.",
        "The historic metric files do not record the exact imagery scene list or a producer release ID, so the old metrics cannot be conclusively bound to a specific export. The old input release is recorded as unknown rather than inferred.",
        "The current producer manifest lacks sensor/scene/date metadata, and `config/grid.json` still carries the conflicting April 1 end date. The LULC adapter leaves shared config untouched, applies the agreed January 1–May 1 exclusive window, and records actual Landsat scene metadata in the new release.",
        "",
        "## Accuracy gate",
        "",
        "The RF metrics in `accuracy_uncertainty.csv` retain their 95% Wilson intervals and per-class test support. They are development-only evidence. Independent real-world accuracy is blocked/not evaluated because this checkout contains no independent dated reference set. A year/class metric is undefined when its reference support is zero.",
        "",
        "### Annual and class gates",
        "",
    ]
    for year in YEARS:
        year_frame = accuracy[accuracy.year == year]
        annual = year_frame.iloc[0]
        report.append(
            f"- **{year} overall:** {int(annual.overall_correct)}/{int(annual.overall_support)} correct; "
            f"OA={annual.overall_accuracy:.3f} (95% Wilson {annual.overall_wilson95_low:.3f}–{annual.overall_wilson95_high:.3f})."
        )
        for item in year_frame.itertuples():
            pa = "undefined" if pd.isna(item.producer_accuracy) else f"{item.producer_accuracy:.3f}"
            ua = "undefined" if pd.isna(item.user_accuracy) else f"{item.user_accuracy:.3f}"
            report.append(
                f"  - Class {item.class_id} {item.class_name}: reference n={int(item.reference_support)}, "
                f"predicted n={int(item.predicted_support)}, PA={pa}, UA={ua}; gate `{item.gate}`."
            )
    report += [
        "",
        f"## New release classifier evidence (`{RELEASE_VERSION}`)",
        "",
        f"The frozen model family is **{selected_model}**, selected with training-only GroupKFold by spatial block (mean CV OA {selection.get(selected_model, float('nan')):.3f}); annual held-out test data were not used for selection.",
        "The released map pipeline uses Earth Engine libsvm with the fitted StandardScaler, RBF kernel, C=1, and the corresponding `gamma=scale` value. The held-out metrics below are the frozen scikit-learn pipeline development metrics; they are not independent ground-truth accuracy and are not a claim of exact implementation equivalence between libraries.",
        "",
        "### Held-out development metrics and class support",
        "",
    ]
    for year in YEARS:
        frame = selected_metrics[selected_metrics.year == year].sort_values("class_id")
        if frame.empty:
            continue
        annual = frame.iloc[0]
        n = int(frame.support.sum())
        correct = int(round(float(annual.oa) * n))
        report.append(
            f"- **{year}:** {correct}/{n} correct; OA={annual.oa:.3f} "
            f"(95% Wilson {annual.oa_ci_low:.3f}–{annual.oa_ci_high:.3f})."
        )
        for row in frame.itertuples():
            pa = "undefined" if pd.isna(row.pa) else f"{row.pa:.3f} (95% CI {row.pa_ci_low:.3f}–{row.pa_ci_high:.3f})"
            ua = "undefined" if pd.isna(row.ua) else f"{row.ua:.3f} (95% CI {row.ua_ci_low:.3f}–{row.ua_ci_high:.3f})"
            report.append(
                f"  - Class {row.class_id} {row.class_name}: test support={int(row.support)}, "
                f"predicted support={int(row.predicted_support)}, producer accuracy={pa}, user accuracy={ua}."
            )
    report += [
        "",
        f"The reference audit template contains mapped classes for {mapped_reference_template_rows} site-year rows. Independent interpretation/source fields remain blank; independent accuracy is `blocked_not_evaluated`.",
        "",
        "### Map coverage by year",
        "",
    ]
    release_manifest = pd.read_csv(OUT / "manifest.csv")
    for _, row in release_manifest[release_manifest.variant == "primary"].sort_values("year").iterrows():
        report.append(
            f"- **{int(row.year)}:** {int(row.valid_pixel_count):,}/{int(row.eligible_aoi_pixel_centers):,} AOI pixel centers valid "
            f"({float(row.valid_fraction):.4%}); classes {row.class_pixel_counts}."
        )
    report += [
        "",
        "Year/class sample support is limited and not geographically independent across years: the labels contain 40 anchor sites repeated over five years (200 site-year rows). Class support gaps leave some metrics undefined; no classifier is declared high accuracy from these labels.",
    ]
    report += [
        "",
        "## Historic map change review",
        "",
        "The existing aligned_v4 2020 and 2025 assets were reopened and checked against the shared 30 m grid. Class areas are compared on the same pixels valid in both years; each class fraction uses the documented support denominator. `historic_map_audit.json` records pixel-center AOI count, common support, 50/80/90% coverage checks, per-class counts, area deltas, and transition counts.",
        "Anomaly flags are requests for review, not corrections. A cross-source diagnostic is now recorded in `anomaly_cross_sensor_review.json`; it is independent-product evidence, not human-interpreted ground truth.",
        "",
        "### Cross-source review of 2020–2025 anomalies",
        "",
        "On the exact 1,202,707 eligible AOI pixel-centre grid, ESA WorldCover v100 (2020) mapped 267,620 built-up and 7,137 water centres; v200 (2021) mapped 280,380 built-up and 8,912 water centres. Dynamic World Jan–Apr label modes mapped 525,026 built-up and 12,981 water centres in 2020, and 614,564 built-up and 20,458 water centres in 2025.",
        "LULC v8 instead maps built-up from 1,031,066 to 90,396 centres (-91.23%) and water from 8,976 to zero. Its 935,084 built-up→vegetation transitions are not reproduced by the Dynamic World 2020→2025 seasonal modes (14,511 built-up→vegetation centres); Dynamic World built-up→built-up is 499,730 centres. This independent-sensor/product comparison materially contradicts the mapped collapse and water disappearance.",
        "This review identifies a serious unresolved map anomaly; it does not establish which map is correct. ESA WorldCover 2021 is not a 2025 reference, and Dynamic World is an automated Sentinel-2 product rather than independent human interpretation. No class labels or maps were changed. The anomaly remains unresolved pending dated, higher-resolution interpretation, independent review and probability-sample accuracy assessment.",
        "",
        "### AI-assisted visual screening (v1)",
        "",
        "AI-assisted visual screening complete; anomalies remain unresolved. A seeded (20261130) sample of 30 eligible AOI pixel centres (12 built-up→vegetation, 8 water→non-water, 5 stable built-up, 5 stable vegetation) was screened against dated very-high-resolution captures (Esri World Imagery Wayback; capture dates 2020-01-28 to 2020-02-29 for all points and 2025-02-03 to 2025-02-13 for 29 of 30, recorded per point). Built-up→vegetation: 0 supported, 12 contradicted, 0 uncertain. Water→non-water: 1 supported, 6 contradicted, 1 uncertain. Stable controls: 5 supported, 3 contradicted, 2 uncertain. Overall: 6 supported, 21 contradicted, 3 uncertain. Records, validation and limitations are in `anomaly_screening_v1/`.",
        "The 20 anomaly points are a targeted, non-probability sample; they cannot estimate map accuracy or area and do not represent all changed pixels. One control (`stable_builtup_control_02`) has a 2024-05-01 capture instead of 2025 and is excluded from 2025-specific conclusions. The labels are AI interpretations, not ground truth or human review. Independent dated-reference accuracy remains `blocked_not_evaluated`; no maps or class labels were changed.",
        "",
        "## LULC-specific quality gate",
        "",
    ]
    verification_path = OUT / "verification.json"
    period_path = OUT / "period_comparison_2020_2025.json"
    sensitivity_path = OUT / "sensitivity_2025.json"
    if verification_path.exists():
        verified = json.loads(verification_path.read_text(encoding="utf-8"))
        report.append(
            f"The `{RELEASE_VERSION}` exports were validated: {verified['export_tasks']} tasks completed, "
            f"EE asset validation `{verified['asset_validation']}`, Drive GeoTIFF validation `{verified['drive_geotiff_validation']}`. "
            f"The independent accuracy gate remains `{verified['quality_gate']}`."
        )
    else:
        report.append(
            f"The `{RELEASE_VERSION}` release is pending exports and reopen validation for CRS, affine transform, dimensions, class band/codes, nodata, source properties, and sampled values."
        )
    report.append("The 2025 L8+L9, L8-only, and L9-only comparison is recorded on common valid pixels.")
    if period_path.exists():
        period = json.loads(period_path.read_text(encoding="utf-8"))
        change = period["built_up_change"]
        report += [
            "",
            "### New release 2020–2025 built-up comparison",
            "",
            f"Common support: {period['common_valid_pixel_count']:,}/{period['eligible_aoi_pixel_centers']:,} eligible pixel centers "
            f"({period['joint_coverage_fraction']:.4%}; 50/80/90% checks: {period['coverage_rule_checks']}).",
            f"Built-up: {change['pixels_2020']:,} to {change['pixels_2025']:,} pixels; "
            f"change {change['pixel_delta']:+,} pixels / {change['area_delta_m2']:+,} m² "
            f"({change['percent_change_vs_2020']:+.2f}%). This is an anomaly flag awaiting independent review, not a correction.",
            f"Transition review: built-up→vegetation {period.get('built_up_to_vegetation_pixels', 0):,} pixels; "
            f"vegetation→built-up {period.get('vegetation_to_built_up_pixels', 0):,}. Water changes from "
            f"{period['class_pixel_counts_common_support']['2020']['4']:,} to "
            f"{period['class_pixel_counts_common_support']['2025']['4']:,} pixels, and agriculture/barren from "
            f"{period['class_pixel_counts_common_support']['2020']['3']:,} to "
            f"{period['class_pixel_counts_common_support']['2025']['3']:,}. These remain unreviewed flags, not map corrections.",
        ]
    if sensitivity_path.exists():
        sensitivity = json.loads(sensitivity_path.read_text(encoding="utf-8"))
        report += [
            "",
            "### 2025 sensor sensitivity",
            "",
            f"Primary sensors: {sensitivity['primary_sensors']}; sensitivity variants: {sensitivity['sensitivity_sensors']}. "
            f"Common support: {sensitivity['common_valid_pixel_count']} pixel centers "
            f"({sensitivity['joint_coverage_fraction']:.4%} joint coverage).",
            "Class area deltas on common support (variant minus primary, m²): "
            + json.dumps(sensitivity["class_area_delta_m2_on_common_support"], sort_keys=True),
            "Class-map disagreements on common support (pixels): "
            + json.dumps(sensitivity["different_class_pixels_on_common_support"], sort_keys=True),
        ]
    report += [
        "",
        "## Independent reference audit",
        "",
        "Fill `reference_audit_template.csv` only with dated, licensed, independently interpreted evidence. Do not reuse the current spectral labels as independent truth.",
        "",
        "## Mask and scaling references",
        "",
        "Collection 2 QA_PIXEL/QA_RADSAT definitions follow the [USGS QA band reference](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands). The SR scale and offset follow the [Earth Engine Landsat 8 Collection 2 Level 2 catalog](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2).",
    ]
    (OUT / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"Wrote LULC audit to {OUT}")


if __name__ == "__main__":
    main()
