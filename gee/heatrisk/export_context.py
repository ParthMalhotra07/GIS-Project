#!/usr/bin/env python3
"""Export per-cell population and building metrics on the 300 m analysis lattice.

Writes ``data/heatrisk/context_per_cell.csv`` with, for each cell_id:
  population_2020           GHS-POP R2023A residents (JRC/GHSL/P2023A/GHS_POP/2020)
  bldg_presence_YYYY        mean building presence (0–1) from Open Buildings 2.5D Temporal
  bldg_height_m_YYYY        mean building height (m) over pixels with presence > 0.5
  bldg_count_YYYY           sum of building_fractional_count
for YYYY in 2016..2023 (GOOGLE/Research/open-buildings-temporal/v1).

Grid: EPSG:32643, crs_transform [300,0,776640,0,-300,1433340], 110 x 112, i.e. the
300 m lattice of analysis/change/cells.gpkg (cell r{row}_c{col}). Values are pulled as
NPY through getDownloadURL (no rasterio, no earthengine CLI).

Usage (needs an authenticated Earth Engine session):
    python gee/heatrisk/export_context.py --project gis-landcover-bengaluru-515517
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

CRS = "EPSG:32643"
T300 = [300, 0, 776640, 0, -300, 1433340]
T30 = [30, 0, 776640, 0, -30, 1433340]
W, H = 110, 112
YEARS = range(2016, 2024)
OUT = ROOT / "data/heatrisk/context_per_cell.csv"


def to300(img, reducer):
    return (img.reproject(crs=CRS, crsTransform=T30)
            .reduceResolution(reducer=reducer, maxPixels=1024)
            .reproject(crs=CRS, crsTransform=T300))


def to300_from_fine(img, reducer, fine=None):
    """Open Buildings is 4 m effective; aggregate at 5 m then to 300 m (60x60 = 3600 px)."""
    if fine is None:
        fine = [5, 0, 776640, 0, -5, 1433340]
    return (img.reproject(crs=CRS, crsTransform=fine)
            .reduceResolution(reducer=reducer, maxPixels=4096)
            .reproject(crs=CRS, crsTransform=T300))


def fetch(img) -> np.ndarray:
    url = img.getDownloadURL({"format": "NPY", "crs": CRS, "crs_transform": T300, "dimensions": [W, H]})
    with urllib.request.urlopen(url) as r:
        arr = np.load(io.BytesIO(r.read()))
    return arr[arr.dtype.names[0]] if arr.dtype.names else arr


def build_images():
    import ee
    pop = ee.Image("JRC/GHSL/P2023A/GHS_POP/2020").select("population_count")
    density = pop.divide(ee.Image.pixelArea())                       # residents per m²
    out = {"population_2020": to300(density, ee.Reducer.mean()).multiply(300 * 300)}
    col = ee.ImageCollection("GOOGLE/Research/open-buildings-temporal/v1")
    for y in YEARS:
        t = ee.Date.fromYMD(y, 6, 30).millis().divide(1000)
        img = col.filter(ee.Filter.eq("inference_time_epoch_s", t)).mosaic()
        pres = img.select("building_presence")
        h = img.select("building_height").updateMask(pres.gt(0.5))
        out[f"bldg_presence_{y}"] = to300_from_fine(pres, ee.Reducer.mean())
        out[f"bldg_height_m_{y}"] = to300_from_fine(h, ee.Reducer.mean())
        out[f"bldg_count_{y}"] = to300_from_fine(img.select("building_fractional_count"), ee.Reducer.sum())
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", required=True)
    ap.add_argument("--output", type=Path, default=OUT)
    a = ap.parse_args(argv)
    import ee
    ee.Initialize(project=a.project)
    from heatrisk.data import load_cells
    cells = load_cells()
    arrays = {k: fetch(v).astype(float) for k, v in build_images().items()}
    for k, v in arrays.items():
        if v.shape != (H, W):
            raise ValueError(f"{k}: got {v.shape}, expected {(H, W)}")
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["cell_id", *arrays])
        for cid, r, c in zip(cells.cell_id, cells.row, cells.col, strict=True):
            w.writerow([cid, *[("" if not np.isfinite(v[r, c]) else f"{v[r, c]:.4f}") for v in arrays.values()]])
    print(f"wrote {a.output} ({len(cells)} cells, {len(arrays)} columns)")


if __name__ == "__main__":
    main()
