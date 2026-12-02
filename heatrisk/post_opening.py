"""Compare matched Yellow Line cells across the 2025 and 2026 Landsat dry seasons."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen
import warnings

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT

from gee.prep.shared_contract import bitmask, bounds, cell_counts, eligible_pixels, load, sha256
from . import metro
from .data import ROOT, load_cells, load_thermal
from .metrics import relative

CATALOG = "https://planetarycomputer.microsoft.com/api/stac/v1"
TOKEN_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsateuwest/landsat-c2"
BLOB_HOST = "landsateuwest.blob.core.windows.net"
SENSORS = {"landsat-8": "LC08", "landsat-9": "LC09"}
BASELINE = 2025
FOLLOWUP = 2026
MIN_OBSERVATIONS = 2


def read_json(url):
    with urlopen(url, timeout=60) as response:
        return json.load(response)


def scenes(year, geometry):
    query = urlencode({"collections": "landsat-c2-l2", "bbox": ",".join(map(str, bounds(geometry))),
                       "datetime": f"{year}-01-01T00:00:00Z/{year}-04-30T23:59:59Z", "limit": 100})
    page = read_json(f"{CATALOG}/search?{query}")
    if any(link["rel"] == "next" for link in page["links"]):
        raise ValueError("Landsat search returned an incomplete inventory")
    items = sorted((item for item in page["features"]
                    if item["properties"]["platform"] in SENSORS
                    and item["id"].split("_")[1] == "L2SP" and item["id"].endswith("_T1")),
                   key=lambda item: item["id"])
    if not items or len({item["id"] for item in items}) != len(items):
        raise ValueError(f"Missing or duplicated Landsat scenes in {year}")
    return items


def read_scene(item, grid, token):
    settings = {"crs": grid["crs"], "transform": Affine(*grid["transform"]),
                "width": grid["width"], "height": grid["height"]}

    def band(key):
        href = item["assets"][key]["href"]
        if urlsplit(href).hostname != BLOB_HOST:
            raise ValueError(f"Unexpected Landsat asset host for {item['id']}")
        try:
            with rasterio.open(href + "?" + token) as src, WarpedVRT(src, **settings) as vrt:
                return vrt.read(1, masked=True)
        except rasterio.errors.RasterioError:
            raise RuntimeError(f"Could not read {key} for scene {item['id']}") from None

    with rasterio.Env(GDAL_HTTP_TIMEOUT="30", GDAL_HTTP_MAX_RETRY="2",
                      GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        temperature = band("lwir11")
        if not temperature.count():
            return np.full(temperature.shape, np.nan, dtype=np.float32)
        qa, sat = band("qa_pixel"), band("qa_radsat")
    contract = grid["source_contract"]
    adapter = contract["sensors"][SENSORS[item["properties"]["platform"]]]
    excluded = set(adapter["shared_radsat_excluded_bits"]) | set(adapter["thermal_saturation_bits"])
    clear = ((qa.data & bitmask(adapter["qa_pixel_excluded_bits"])) == 0
             ) & ((sat.data & bitmask(excluded)) == 0)
    valid = clear & (temperature.data > 0)
    for mask in (temperature, qa, sat):
        valid &= ~np.ma.getmaskarray(mask)
    values = temperature.data.astype(np.float32) * contract["thermal_scale"] + contract["thermal_offset"] - 273.15
    return np.where(valid, values, np.nan)


def composite(items, grid, token, pool):
    stack = np.stack(list(pool.map(lambda item: read_scene(item, grid, token), items)))
    observations = np.isfinite(stack).sum(axis=0)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        median = np.nanmedian(stack, axis=0)
    median[observations < MIN_OBSERVATIONS] = np.nan
    return median


def compare(cells, rel, stations, eligible, before, after):
    assignment = metro.assign(cells, stations)
    treated, controls = metro._match(rel, assignment)
    joint = eligible & np.isfinite(before) & np.isfinite(after)
    selection = (cells.row, cells.col)
    denominator = cell_counts(eligible)[selection]
    observed = cell_counts(joint)[selection]
    if not np.array_equal(denominator, cells.eligible_pixels):
        raise ValueError("Analysis-cell counts do not match the canonical pixel support")
    pixel_change = np.where(joint, after - before, 0.0)
    h, w = pixel_change.shape
    total = pixel_change.reshape(h // 10, 10, w // 10, 10).sum(axis=(1, 3))[selection]
    change = np.divide(total, observed, out=np.full(len(cells), np.nan), where=observed > 0)
    coverage = observed / denominator
    results = {}
    for minimum in (0.5, 0.8, 0.9):
        ok = coverage >= minimum
        retained = ok[treated] & np.all(ok[controls], axis=1)
        groups = assignment["nearest_yellow"][treated[retained]]
        unique = np.unique(groups)
        effect = change[treated[retained]] - change[controls[retained]].mean(axis=1)
        record = {"eligible_cells": int(ok.sum()), "matched_treated_cells": int(retained.sum()),
                  "stations": int(len(unique))}
        if len(unique) >= 2:
            rng = np.random.default_rng(metro.SEED)
            clusters = [effect[groups == station] for station in unique]
            boot = [np.concatenate([clusters[i] for i in draw]).mean()
                    for draw in rng.integers(len(unique), size=(metro.BOOT, len(unique)))]
            record.update(contrast_c=float(effect.mean()),
                          ci95_station_bootstrap_c=[float(v) for v in np.percentile(boot, [2.5, 97.5])])
        results[str(minimum)] = record
    return {"candidate_treated_cells": int(len(treated)), "joint_pixels": int(joint.sum()),
            "coverage_sensitivity": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    grid, geometry = load()
    token = read_json(TOKEN_URL)["token"]
    inventory = {year: scenes(year, geometry) for year in (BASELINE, FOLLOWUP)}
    eligible = eligible_pixels(grid, geometry)
    with ThreadPoolExecutor(max_workers=6) as pool:
        before, after = [composite(items, grid, token, pool) for items in inventory.values()]
    cells = load_cells()
    stations_path = ROOT / "data/heatrisk/metro_stations.csv"
    result = compare(cells, relative(load_thermal(cells)), metro.load_stations(stations_path),
                     eligible, before, after)
    result.update(status="exploratory" if "contrast_c" in result["coverage_sensitivity"]["0.8"]
                  else "insufficient_support", catalog=CATALOG, grid_id=grid["grid_id"],
                  minimum_clear_observations_per_season=MIN_OBSERVATIONS, primary_coverage=0.8,
                  pre_opening_window=["2025-01-01", "2025-05-01"],
                  post_opening_window=["2026-01-01", "2026-05-01"],
                  station_source_sha256=sha256(stations_path),
                  scene_ids={year: [item["id"] for item in items] for year, items in inventory.items()},
                  interpretation="Matched observational surface-temperature contrast using straight-line station buffers.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
