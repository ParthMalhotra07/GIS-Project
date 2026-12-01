#!/usr/bin/env python3
"""Draw the map-blind probability sample for LULC v8 reference interpretation.

Design: simple random sample without replacement of n eligible pixel centres
(inclusive AOI pixel-centre rule on the confirmed EPSG:32643 30 m grid; frame
size 1,202,707). The map is NOT read, so the interpreter cannot see predicted
classes. Map classes are attached afterwards (extract_map_classes_code_editor.js).

Sample size: worst-case SE(OA) = sqrt(0.25 / n) = 0.029 for n = 300, i.e. a
95% CI half-width of about +/-5.7 points per year. Under SRS, rare mapped
classes receive few points, so class-specific estimates are reported only
where support allows (see estimate_accuracy.py).
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/lulc/release/lulc_v8/accuracy_reference_v1"
SEED = 20261201
N = 300
FRAME_SIZE = 1_202_707


def eligible_frame() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict]:
    grid = json.loads((ROOT / "config/grid.json").read_text(encoding="utf-8"))
    aoi = json.loads((ROOT / "config/aoi.geojson").read_text(encoding="utf-8"))
    ring = aoi["features"][0]["geometry"]["coordinates"][0][:-1]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    t = grid["transform"]
    cols, rows = np.meshgrid(np.arange(grid["width"]), np.arange(grid["height"]))
    x = t[2] + (cols + 0.5) * t[0]
    y = t[5] + (rows + 0.5) * t[4]
    lon, lat = Transformer.from_crs(grid["crs"], "EPSG:4326", always_xy=True).transform(x, y)
    ok = (lon >= min(xs)) & (lon <= max(xs)) & (lat >= min(ys)) & (lat <= max(ys))
    return rows[ok], cols[ok], lon[ok], lat[ok], grid


def draw() -> list[dict]:
    rows, cols, lon, lat, grid = eligible_frame()
    if rows.size != FRAME_SIZE:
        raise RuntimeError(f"eligible frame {rows.size} != {FRAME_SIZE}")
    pick = np.sort(np.random.default_rng(SEED).choice(rows.size, size=N, replace=False))
    return [{"ref_id": f"R{i + 1:03d}", "cell_row": int(rows[k]), "cell_col": int(cols[k]),
             "longitude": round(float(lon[k]), 7), "latitude": round(float(lat[k]), 7)}
            for i, k in enumerate(pick)]


def main() -> None:
    sample = draw()
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "sample.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sample[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(sample)
    (OUT / "design.json").write_text(json.dumps({
        "design": "simple random sampling without replacement, map-blind",
        "frame": "eligible inclusive-AOI pixel centres, EPSG:32643 30 m grid DAYAL_32643_30M_BBOX_V1",
        "frame_size": FRAME_SIZE, "n": N, "seed": SEED, "rng": "numpy.random.default_rng(seed).choice",
        "inclusion_probability": N / FRAME_SIZE,
        "sample_size_rationale": "worst-case SE(OA)=sqrt(0.25/n)=0.0289; 95% CI half-width ~0.057 per year",
        "reference_years": "2020 and 2025 evaluated where a dated VHR capture falls in the map year; "
                           "2015/2010 availability reported; 2005 has no dated VHR in the source",
        "blinding": "sample drawn and interpreted without reading the map; map classes attached afterwards",
    }, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(sample)} points")


if __name__ == "__main__":
    main()
