#!/usr/bin/env python3
"""Attach LULC v8 class values to the frozen map-blind accuracy sample.

Reads exact grid-cell centres from sample.csv and exact published Earth Engine
assets. Masked classes are recorded as -1. Existing output files are preserved.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import ee

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "results/lulc/release/lulc_v8/accuracy_reference_v1"
PROJECT = "gis-landcover-bengaluru-515517"
ASSET_ROOT = f"projects/{PROJECT}/assets/final/lulc_v8/"
NAMES = ["lulc_2005", "lulc_2010", "lulc_2015", "lulc_2020",
         "lulc_2025_primary", "lulc_2025_l8_only", "lulc_2025_l9_only"]
TRANSFORM = [30, 0, 776640, 0, -30, 1433340]


def extract(output: Path) -> int:
    sample_path = DIR / "sample.csv"
    with sample_path.open(encoding="utf-8-sig", newline="") as stream:
        sample = list(csv.DictReader(stream))
    ids = [row["ref_id"] for row in sample]
    if len(sample) != 300 or len(set(ids)) != len(ids):
        raise ValueError("Expected 300 unique frozen sample IDs")
    if output.exists():
        raise FileExistsError(f"Preserving existing output: {output}")

    ee.Initialize(project=PROJECT)
    features = []
    for row in sample:
        r, c = int(row["cell_row"]), int(row["cell_col"])
        x, y = TRANSFORM[2] + (c + .5) * TRANSFORM[0], TRANSFORM[5] + (r + .5) * TRANSFORM[4]
        features.append(ee.Feature(ee.Geometry.Point([x, y], "EPSG:32643"),
                                   {"ref_id": row["ref_id"], "cell_row": r, "cell_col": c}))
    images = []
    for name in NAMES:
        image = ee.Image(ASSET_ROOT + name)
        band = next((b for b in image.getInfo()["bands"] if b["id"] == "class_id"), None)
        if band is None or (band["crs"], band["crs_transform"], band["dimensions"]) != (
                "EPSG:32643", TRANSFORM, [1100, 1120]):
            raise ValueError(f"{name}: class asset differs from the confirmed grid")
        # Sentinel -1 keeps all sample rows, including masked sensor-variant cells.
        images.append(image.select("class_id").unmask(-1, False).toInt16().rename(name))
    projection = images[0].projection()
    features_out = ee.Image.cat(images).sampleRegions(
        collection=ee.FeatureCollection(features),
        properties=["ref_id", "cell_row", "cell_col"],
        projection=projection,
        geometries=False,
    ).getInfo()["features"]
    by_id = {feature["properties"]["ref_id"]: feature["properties"] for feature in features_out}
    if len(by_id) != len(sample) or set(by_id) != set(ids):
        raise ValueError("Earth Engine extraction omitted or duplicated sample points")

    output.parent.mkdir(parents=True, exist_ok=True)
    fields = ["ref_id", "cell_row", "cell_col", *NAMES]
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in sample:
            writer.writerow({key: by_id[row["ref_id"]][key] for key in fields})
    return len(features_out)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DIR / "map_classes.csv")
    args = parser.parse_args()
    print(f"Extracted {extract(args.output)} sample map records to {args.output}")


if __name__ == "__main__":
    main()
