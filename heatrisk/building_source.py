"""Sample the public Open Buildings 2016 and 2023 endpoints on the heat-risk grid."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.request import urlopen

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT

from .data import CELL_M, CRS, ORIGIN_X, ORIGIN_Y, ROOT, load_cells

BUCKET = "https://storage.googleapis.com/open-buildings-temporal-data"
MANIFEST = BUCKET + "/v1/manifests/3b_EPSG_32643_{year}_06_30.json"
YEARS = (2016, 2023)
OVERVIEW_FACTOR = 32
SAMPLE_M = 20


def intersecting_tiles(year, bounds):
    url = MANIFEST.format(year=year)
    with urlopen(url, timeout=60) as response:
        raw = response.read()
    manifest = json.loads(raw)
    prefix = manifest["uriPrefix"].replace("gs://open-buildings-temporal-data", BUCKET, 1)
    if not prefix.startswith(BUCKET + "/"):
        raise ValueError("Unexpected Open Buildings raster location")
    west, south, east, north = bounds
    urls = []
    for group in manifest["tilesets"]:
        for tile in group["sources"]:
            a, d = tile["affineTransform"], tile["dimensions"]
            left, top = a["translateX"], a["translateY"]
            right = left + d["width"] * a["scaleX"]
            bottom = top + d["height"] * a["scaleY"]
            if left < east and right > west and bottom < north and top > south:
                urls.append(prefix + tile["uris"][0])
    if not urls:
        raise ValueError(f"No Open Buildings tiles for {year}")
    return sorted(urls), {"url": url, "sha256": hashlib.sha256(raw).hexdigest(), "tiles": sorted(urls)}


def endpoint(year, cells):
    nrows, ncols = int(cells.row.max() + 1), int(cells.col.max() + 1)
    samples = int(CELL_M / SAMPLE_M)
    height, width = nrows * samples, ncols * samples
    bounds = (ORIGIN_X, ORIGIN_Y - height * SAMPLE_M, ORIGIN_X + width * SAMPLE_M, ORIGIN_Y)
    urls, source = intersecting_tiles(year, bounds)
    transform = from_origin(ORIGIN_X, ORIGIN_Y, SAMPLE_M, SAMPLE_M)
    pres = np.full((height, width), np.nan, dtype=np.float32)
    bldg_height = np.full_like(pres, np.nan)
    with rasterio.Env(GDAL_HTTP_TIMEOUT="45", GDAL_HTTP_MAX_RETRY="2",
                      GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        for url in urls:
            with rasterio.open(url) as native:
                if str(native.crs) != CRS or native.descriptions[1:] != ("building_height", "building_presence"):
                    raise ValueError("Unexpected Open Buildings grid or band order")
                overviews = native.overviews(2)
                index = min(range(len(overviews)), key=lambda i: abs(overviews[i] - OVERVIEW_FACTOR))
            with rasterio.open(url, OVERVIEW_LEVEL=index) as src:
                if not 2 <= src.res[0] <= SAMPLE_M:
                    raise ValueError("Missing suitable Open Buildings raster overview")
                with WarpedVRT(src, crs=CRS, transform=transform, width=width, height=height) as vrt:
                    for r in range(0, height, 600):
                        if ORIGIN_Y - r * SAMPLE_M < src.bounds.bottom:
                            break
                        end = min(height, r + 600)
                        if ORIGIN_Y - end * SAMPLE_M > src.bounds.top:
                            continue
                        h, p = vrt.read([2, 3], window=((r, end), (0, width)), masked=True)
                        fill = ~np.ma.getmaskarray(p) & (p.data >= 0) & (p.data <= 1)
                        fill &= np.isnan(pres[r:end])
                        pres[r:end][fill] = p.data[fill]
                        valid_height = fill & ~np.ma.getmaskarray(h) & (h.data > 0) & (h.data <= 100)
                        bldg_height[r:end][valid_height] = h.data[valid_height]
    bldg_height[pres <= 0.5] = np.nan
    columns = []
    for values in (pres, bldg_height):
        grid = values.reshape(nrows, samples, ncols, samples)
        count = np.isfinite(grid).sum(axis=(1, 3))[cells.row, cells.col]
        total = np.nansum(grid, axis=(1, 3), dtype=np.float64)[cells.row, cells.col]
        minimum = 0.9 * samples**2 if values is pres else 1
        columns.append(np.divide(total, count, out=np.full(len(cells), np.nan), where=count >= minimum))
    source.update(presence_cells=int(np.isfinite(columns[0]).sum()),
                  height_cells=int(np.isfinite(columns[1]).sum()))
    if source["presence_cells"] < 0.95 * len(cells) or source["height_cells"] == 0:
        raise ValueError(f"Incomplete or empty Open Buildings coverage for {year}")
    return columns, source


def main(argv=None):
    import csv

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data/heatrisk/context_per_cell.csv")
    args = parser.parse_args(argv)
    cells = load_cells()
    columns, sources = {}, {}
    for year in YEARS:
        (presence, height), sources[year] = endpoint(year, cells)
        columns[f"bldg_presence_{year}"] = presence
        columns[f"bldg_height_m_{year}"] = height
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as stage:
        candidate = Path(stage) / args.output.name
        with candidate.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["cell_id", *columns])
            for cid, *values in zip(cells.cell_id, *columns.values(), strict=True):
                writer.writerow([cid, *[f"{v:.6f}" if np.isfinite(v) else "" for v in values]])
        metadata = {"source": "Google Open Buildings 2.5D Temporal V1 (CC BY 4.0)", "years": sources,
                    "sample_m": SAMPLE_M, "target_source_overview_factor": OVERVIEW_FACTOR, "height_threshold": 0.5,
                    "presence_definition": "Mean uncalibrated building confidence in each full lattice square",
                    "context_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest()}
        candidate.replace(args.output)
    args.output.with_suffix(".json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
