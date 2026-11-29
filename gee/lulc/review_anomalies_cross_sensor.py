#!/usr/bin/env python3
"""Compare flagged LULC anomalies with independent, co-gridded products.

This is a cross-source diagnostic, not a reference-label accuracy assessment.
It does not edit or replace any LULC map.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import ee

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/lulc/release/lulc_v8/anomaly_cross_sensor_review.json"
PROJECT = "gis-landcover-bengaluru-515517"
ASSET_ROOT = f"projects/{PROJECT}/assets/final/lulc_v8"


def main() -> None:
    ee.Initialize(project=PROJECT)
    grid = json.loads((ROOT / "config/grid.json").read_text(encoding="utf-8"))
    aoi_doc = json.loads((ROOT / "config/aoi.geojson").read_text(encoding="utf-8"))
    ring = aoi_doc["features"][0]["geometry"]["coordinates"][0]
    xs, ys = [p[0] for p in ring[:-1]], [p[1] for p in ring[:-1]]
    projection = ee.Projection(grid["crs"], grid["transform"])
    region = ee.Geometry.Rectangle(grid["bounds"], grid["crs"], False)
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    inside = (lonlat.select("longitude").gte(min(xs))
              .And(lonlat.select("longitude").lte(max(xs)))
              .And(lonlat.select("latitude").gte(min(ys)))
              .And(lonlat.select("latitude").lte(max(ys))))
    reduce_args = {
        "geometry": region, "crs": grid["crs"],
        "crsTransform": grid["transform"], "maxPixels": 10_000_000,
        "tileScale": 4,
    }

    images = {
        "lulc_v8_2020": ee.Image(f"{ASSET_ROOT}/lulc_2020").select("class_id"),
        "lulc_v8_2025": ee.Image(f"{ASSET_ROOT}/lulc_2025_primary").select("class_id"),
        "esa_worldcover_2020": ee.ImageCollection("ESA/WorldCover/v100").first().select("Map"),
        "esa_worldcover_2021": ee.ImageCollection("ESA/WorldCover/v200").first().select("Map"),
    }
    for year in (2020, 2025):
        dw = (ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1")
              .filterDate(f"{year}-01-01", f"{year}-05-01")
              .filterBounds(ee.Geometry.Rectangle([min(xs), min(ys), max(xs), max(ys)]))
              .select("label").mode())
        images[f"dynamic_world_{year}_jan_apr_mode"] = dw

    # Normalize each product to the common four-class legend. Unmapped classes
    # remain masked and are reported as excluded rather than forced into a class.
    normalized = {}
    for name, image in images.items():
        image = image.reproject(projection)
        if name.startswith("lulc_v8"):
            cls = image.updateMask(image.gt(0))
        elif name.startswith("esa_worldcover"):
            # ESA codes: tree/shrub/grass -> vegetation; crop/bare -> ag/barren;
            # built-up and permanent water retain their own classes. Wetlands and
            # snow/ice are excluded as no project class maps unambiguously to them.
            cls = image.remap([10, 20, 30, 40, 50, 60, 80], [2, 2, 2, 3, 1, 3, 4])
        else:
            # Dynamic World codes: water=0, trees/grass/flooded vegetation/shrub=1,2,3,5,
            # crops/bare=4,7, built=6. Snow/ice=8 is excluded.
            cls = image.remap([0, 1, 2, 3, 4, 5, 6, 7], [4, 2, 2, 2, 3, 2, 1, 3])
        normalized[name] = cls.rename("class_id").updateMask(inside)

    histograms = {}
    for name, image in normalized.items():
        histograms[name] = image.reduceRegion(
            ee.Reducer.frequencyHistogram(), **reduce_args
        ).getInfo().get("class_id", {})

    transition_histograms = {}
    for label, first, last in (
        ("lulc_v8_2020_to_2025", "lulc_v8_2020", "lulc_v8_2025"),
        ("dynamic_world_2020_to_2025", "dynamic_world_2020_jan_apr_mode",
         "dynamic_world_2025_jan_apr_mode"),
    ):
        pair = (normalized[first].multiply(10).add(normalized[last])
                .rename("transition").updateMask(normalized[first].mask().And(normalized[last].mask())))
        transition_histograms[label] = pair.reduceRegion(
            ee.Reducer.frequencyHistogram(), **reduce_args
        ).getInfo().get("transition", {})

    result = {
        "review_status": "cross_source_review_complete_anomalies_not_resolved",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "Cross-source check of mapped built-up collapse and water disappearance; not independent ground-truth accuracy.",
        "grid": {"crs": grid["crs"], "transform": grid["transform"],
                 "width": grid["width"], "height": grid["height"],
                 "eligible_aoi_pixel_centers": 1_202_707},
        "class_mapping": {
            "1": "built-up", "2": "vegetation", "3": "agriculture/barren", "4": "water",
            "esa_excluded": {"90": "herbaceous wetland", "other": "not mapped"},
            "dynamic_world_excluded": {"8": "snow/ice", "other": "not mapped"},
        },
        "method": "Products were nearest-neighbour reprojected to the confirmed 30 m grid; counts use eligible AOI pixel centres and the same exact affine transform.",
        "raw_class_counts": histograms,
        "four_class_transition_codes": "10*start_class+end_class; class codes follow the project legend",
        "transition_counts": transition_histograms,
        "interpretation": [
            "ESA WorldCover is an independent 10 m land-cover product for 2020 and 2021, not a 2025 reference map.",
            "Dynamic World labels are derived from Sentinel-2 and provide an independent-sensor cross-check for Jan 1 inclusive to May 1 exclusive in 2020 and 2025; the seasonal mode is not a human-interpreted reference set.",
            "Large disagreement means the LULC changes are not corroborated by these independent products. It does not establish which product is correct or validate the LULC map.",
            "No LULC class was changed. The anomalies remain unresolved pending dated, higher-resolution human interpretation and a probability-sample accuracy assessment.",
        ],
        "sources": {
            "lulc_v8": "Parth release assets; producing commit 4c0674800e4419725ca8f819c0e81505954f8ff3",
            "esa_worldcover_2020": "ESA/WorldCover/v100, Map band",
            "esa_worldcover_2021": "ESA/WorldCover/v200, Map band",
            "dynamic_world": "GOOGLE/DYNAMICWORLD/V1, label band; Jan-Apr mode per target year",
        },
    }
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(histograms, indent=2))
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
