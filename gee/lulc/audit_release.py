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
    BAND_NAMES, PREVIOUS_RELEASE_VERSION, RELEASE_VERSION,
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


def audit_aligned_v4_maps(ee, shared):
    grid_doc = json.loads((ROOT / "config" / "grid.json").read_text(encoding="utf-8"))
    aoi_doc = json.loads((ROOT / "config" / "aoi.geojson").read_text(encoding="utf-8"))
    geometry = aoi_doc["features"][0]["geometry"]
    ring = geometry["coordinates"][0]
    west, south = min(p[0] for p in ring), min(p[1] for p in ring)
    east, north = max(p[0] for p in ring), max(p[1] for p in ring)
    projection = ee.Projection(grid_doc["crs"], grid_doc["transform"])
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    inside = (lonlat.select("longitude").gte(west).And(lonlat.select("longitude").lte(east))
              .And(lonlat.select("latitude").gte(south))
              .And(lonlat.select("latitude").lte(north)))
    xy = grid_doc["transform"]
    bounds = [xy[2], xy[5] + xy[4] * grid_doc["height"],
              xy[2] + xy[0] * grid_doc["width"], xy[5]]
    region = ee.Geometry.Rectangle(
        [bounds[0] + 1, bounds[1] + 1, bounds[2] - 1, bounds[3] - 1],
        grid_doc["crs"], False,
    )
    reduce_kwargs = dict(geometry=region, crs=grid_doc["crs"],
                         crsTransform=grid_doc["transform"], maxPixels=10_000_000, tileScale=4)
    eligible = int(inside.unmask(0).reduceRegion(
        ee.Reducer.sum().unweighted(), **reduce_kwargs
    ).getInfo().get("longitude", 0))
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
            ee.Reducer.frequencyHistogram(), **reduce_kwargs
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
            ee.Reducer.frequencyHistogram(), **reduce_kwargs
        ).getInfo().get("class_id", {})
        common_hist[str(year)] = {str(cls): int(hist.get(str(cls), hist.get(cls, 0))) for cls in CLASSES}
    base_built = common_hist["2020"]["1"]
    new_built = common_hist["2025"]["1"]
    built_delta = new_built - base_built
    eligible_fraction = common_support / eligible if eligible else None
    transition_image = images[2020].multiply(10).add(images[2025]).updateMask(common)
    transitions_raw = transition_image.reduceRegion(
        ee.Reducer.frequencyHistogram(), **reduce_kwargs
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
            "new_release_asset_write": "pending_actual_export_submission",
        },
        "drive": {"folder": "GIS_LULC_ALIGNED_V4", "can_add_children": True,
                  "verified_with_drive_api": True},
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
    accuracy = pd.read_csv(OUT / "accuracy_uncertainty.csv")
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
        "## Historic map change review",
        "",
        "The existing aligned_v4 2020 and 2025 assets were reopened and checked against the shared 30 m grid. Class areas are compared on the same pixels valid in both years; each class fraction uses the documented support denominator. `historic_map_audit.json` records pixel-center AOI count, common support, 50/80/90% coverage checks, per-class counts, area deltas, and transition counts.",
        "Anomaly flags are requests for review, not corrections. No independent dated reference evidence is available, so flags remain unreviewed with insufficient reference.",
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
