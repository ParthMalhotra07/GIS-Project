#!/usr/bin/env python3
"""Draw a reproducible, map-stratified sample for AI-assisted anomaly screening."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import ee

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/lulc/release/lulc_v8/anomaly_screening_sample.csv"
PROJECT = "gis-landcover-bengaluru-515517"
SEED = 20261130
# (name, sample size, eligible map transition codes 10*class_2020 + class_2025).
# The water stratum pools 41, 42 and 43; each row keeps its own actual code.
STRATA = {
    1: ("builtup_to_vegetation", 12, (12,)),
    2: ("water_to_nonwater", 8, (41, 42, 43)),
    3: ("stable_builtup_control", 5, (11,)),
    4: ("stable_vegetation_control", 5, (22,)),
}


def main() -> None:
    ee.Initialize(project=PROJECT)
    grid = json.loads((ROOT / "config/grid.json").read_text(encoding="utf-8"))
    aoi = json.loads((ROOT / "config/aoi.geojson").read_text(encoding="utf-8"))
    ring = aoi["features"][0]["geometry"]["coordinates"][0]
    xs, ys = [p[0] for p in ring[:-1]], [p[1] for p in ring[:-1]]
    projection = ee.Projection(grid["crs"], grid["transform"])
    region = ee.Geometry.Rectangle(grid["bounds"], grid["crs"], False)
    lonlat = ee.Image.pixelLonLat().reproject(projection)
    eligible = (lonlat.select("longitude").gte(min(xs))
                .And(lonlat.select("longitude").lte(max(xs)))
                .And(lonlat.select("latitude").gte(min(ys)))
                .And(lonlat.select("latitude").lte(max(ys))))

    i20 = ee.Image(f"projects/{PROJECT}/assets/final/lulc_v8/lulc_2020").select("class_id")
    i25 = ee.Image(f"projects/{PROJECT}/assets/final/lulc_v8/lulc_2025_primary").select("class_id")
    common = i20.gt(0).And(i25.gt(0)).And(eligible)
    transition = i20.multiply(10).add(i25)
    stratum = (transition.eq(12).multiply(1)
               .where(transition.eq(41).Or(transition.eq(42)).Or(transition.eq(43)), 2)
               .where(transition.eq(11), 3)
               .where(transition.eq(22), 4)
               .rename("stratum").updateMask(common))
    stratum = stratum.updateMask(stratum.gt(0))
    requested = {int(code): int(values[1]) for code, values in STRATA.items()}
    sample_image = (stratum.addBands(i20.rename("map_class_2020"))
                    .addBands(i25.rename("map_class_2025")))
    points = sample_image.stratifiedSample(
        numPoints=max(requested.values()), classBand="stratum", region=region,
        scale=30, projection=projection, seed=SEED, geometries=True,
        tileScale=4, dropNulls=True,
    ).getInfo()["features"]
    grouped: dict[int, list[dict]] = {code: [] for code in STRATA}
    for feature in points:
        props = feature["properties"]
        code = int(props["stratum"])
        if len(grouped[code]) < requested[code]:
            grouped[code].append(feature)

    rows = []
    for code, (name, target_n, eligible_codes) in STRATA.items():
        if len(grouped[code]) < target_n:
            raise RuntimeError(f"stratum {name} has {len(grouped[code])} samples; expected {target_n}")
        for seq, feature in enumerate(grouped[code], 1):
            lon, lat = feature["geometry"]["coordinates"]
            actual = 10 * int(feature["properties"]["map_class_2020"]) + int(feature["properties"]["map_class_2025"])
            if actual not in eligible_codes:
                raise RuntimeError(f"{name}: sampled transition {actual} not in {eligible_codes}")
            rows.append({
                "sample_id": f"{name}_{seq:02d}", "stratum": name,
                "map_transition_code": 10 * int(feature["properties"]["map_class_2020"])
                + int(feature["properties"]["map_class_2025"]),
                "map_class_2020": int(feature["properties"]["map_class_2020"]),
                "map_class_2025": int(feature["properties"]["map_class_2025"]),
                "longitude": lon,
                "latitude": lat, "target_years": "2020;2025",
                "imagery_2020_date": "", "imagery_2025_date": "",
                "source_2020": "", "source_2025": "",
                "ai_class_2020": "", "ai_class_2025": "",
                "confidence": "", "visual_evidence": "", "limitations": "",
            })
    fields = list(rows[0])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    s2counts = {}
    bounds = ee.Geometry.Rectangle([min(xs), min(ys), max(xs), max(ys)])
    for year in (2020, 2025):
        collection = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
                      .filterDate(f"{year}-01-01", f"{year}-05-01")
                      .filterBounds(bounds))
        s2counts[str(year)] = collection.size().getInfo()
    print(json.dumps({"sample_count": len(rows), "by_stratum": {k: len(v) for k, v in grouped.items()},
                      "seed": SEED, "sentinel2_sr_scene_counts_jan_apr": s2counts,
                      "output": str(OUT.relative_to(ROOT))}, indent=2))


if __name__ == "__main__":
    main()
