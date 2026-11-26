"""Build and export four-band environmental rasters on the shared grid."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
import sys

import ee

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gee.thermal.derive_env import OUTPUT_BANDS

PROJECT = "gis-landcover-bengaluru-515517"
GRID_PATH = ROOT / "config" / "grid.json"
NODATA = -9999
YEARS = (2005, 2010, 2015, 2020, 2025)


def grid_contract() -> dict:
    grid = json.loads(GRID_PATH.read_text(encoding="utf-8"))
    return {
        "grid_id": grid["grid_id"],
        "crs": grid["crs"],
        "transform": grid["transform"],
        "bounds": grid["bounds"],
        "width": grid["width"],
        "height": grid["height"],
    }


def region_for_grid(grid: dict) -> ee.Geometry:
    west, south, east, north = grid["bounds"]
    return ee.Geometry.Rectangle(
        [west + 1, south + 1, east - 1, north - 1],
        proj=ee.Projection(grid["crs"]), geodesic=False
    )


def year_source(year: int) -> tuple[str, dict[str, str], str]:
    if year in (2005, 2010):
        return (
            "LANDSAT/LT05/C02/T1_L2",
            {"SR_B1": "blue", "SR_B2": "green", "SR_B3": "red",
             "SR_B4": "nir", "SR_B5": "swir1", "SR_B7": "swir2",
             "ST_B6": "lst_k"},
            "ST_B6",
        )
    if year in (2015, 2020):
        return (
            "LANDSAT/LC08/C02/T1_L2",
            {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red",
             "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2",
             "ST_B10": "lst_k"},
            "ST_B10",
        )
    if year == 2025:
        return (
            "LANDSAT/LC09/C02/T1_L2",
            {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red",
             "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2",
             "ST_B10": "lst_k"},
            "ST_B10",
        )
    raise ValueError(f"unsupported target year: {year}")


def source_stack(year: int, grid: dict) -> tuple[ee.Image, int]:
    collection_id, band_map, thermal_band = year_source(year)
    region = region_for_grid(grid)
    collection = (
        ee.ImageCollection(collection_id)
        .filterBounds(region)
        .filterDate(f"{year}-01-01", f"{year}-05-01")
        .filter(ee.Filter.eq("PROCESSING_LEVEL", "L2SP"))
    )
    count = collection.size().getInfo()
    if not count:
        raise RuntimeError(f"no L2SP source scenes for {year} in {collection_id}")

    optical_source = [key for key, value in band_map.items() if value != "lst_k"]
    optical_names = [band_map[key] for key in optical_source]

    def scale_mask(image: ee.Image) -> ee.Image:
        qa = image.select("QA_PIXEL")
        # Fill, dilated cloud, cirrus, cloud, shadow and snow bits.
        clear = qa.bitwiseAnd(1 << 0).eq(0)
        for bit in (1, 2, 3, 4, 5):
            clear = clear.And(qa.bitwiseAnd(1 << bit).eq(0))
        clear = clear.And(image.select("QA_RADSAT").eq(0))
        optical = (
            image.select(optical_source, optical_names)
            .multiply(0.0000275)
            .add(-0.2)
            .updateMask(clear)
        )
        thermal = (
            image.select(thermal_band)
            .multiply(0.00341802)
            .add(149.0)
            .rename("lst_k")
            .updateMask(clear)
        )
        optical_count = (
            ee.Image.constant(1).rename("n_opt")
            .updateMask(optical.mask().reduce(ee.Reducer.min()))
        )
        thermal_count = ee.Image.constant(1).rename("n_temp").updateMask(thermal.mask())
        return optical.addBands(thermal).addBands(optical_count).addBands(thermal_count).copyProperties(
            image, ["system:time_start"]
        )

    prepared = collection.map(scale_mask)
    composite = (
        prepared.select(optical_names + ["lst_k"]).median()
        .addBands(prepared.select("n_opt").sum())
        .addBands(prepared.select("n_temp").sum())
        .clip(region)
    )
    return composite, int(count)


def derive_image(stack: ee.Image) -> ee.Image:
    lst_k = stack.select("lst_k")
    red, nir = stack.select("red"), stack.select("nir")
    swir1, green = stack.select("swir1"), stack.select("green")

    def ratio(num: ee.Image, den: ee.Image, name: str) -> ee.Image:
        return num.divide(den).updateMask(den.neq(0)).rename(name).toFloat()

    image = ee.Image.cat([
        lst_k.subtract(273.15).rename("lst_c").toFloat(),
        ratio(nir.subtract(red), nir.add(red), "ndvi"),
        ratio(swir1.subtract(nir), swir1.add(nir), "ndbi"),
        ratio(green.subtract(nir), green.add(nir), "ndwi"),
    ]).select(list(OUTPUT_BANDS))
    return image.set({
        "band_order": ",".join(OUTPUT_BANDS),
        "units": "degC,unitless,unitless,unitless",
        "nodata": NODATA,
        "grid_id": grid_contract()["grid_id"],
    })


def ensure_folders(asset_ids: list[str]) -> None:
    folders: set[str] = set()
    for asset_id in asset_ids:
        parts = asset_id.split("/")
        for idx in range(4, len(parts)):
            folders.add("/".join(parts[:idx]))
    for folder in sorted(folders, key=lambda item: item.count("/")):
        try:
            ee.data.getAsset(folder)
        except Exception:
            try:
                ee.data.createAsset({"type": "FOLDER"}, folder)
            except Exception:
                ee.data.getAsset(folder)


def task_ids(version: str, years: list[int]) -> list[str]:
    data = json.loads((ROOT / "results" / "thermal" / "tasks.json").read_text(encoding="utf-8"))
    return [task_id for row in data if row["version"] == version and row["year"] in years
            for task_id in (row.get("drive_task_id"), row.get("asset_task_id")) if task_id]


def submit(years: list[int], version: str) -> None:
    grid = grid_contract()
    region = region_for_grid(grid)
    if version == "pilot":
        namespace, drive_folder = "pilot/v1", "GIS_ENV_PILOT"
    elif version == "pilot2":
        namespace, drive_folder = "pilot/v2", "GIS_ENV_PILOT_V2"
    else:
        namespace, drive_folder = "final/v1", "GIS_ENV"
    asset_ids = [f"projects/{PROJECT}/assets/thermal/{namespace}/env_{year}" for year in years]
    ensure_folders(asset_ids)
    out_dir = ROOT / "results" / "thermal"
    out_dir.mkdir(parents=True, exist_ok=True)
    prepared = []
    for year, asset_id in zip(years, asset_ids):
        try:
            ee.data.getAsset(asset_id)
        except Exception:
            pass
        else:
            raise RuntimeError(f"refusing to overwrite existing asset {asset_id}")
        stack, scene_count = source_stack(year, grid)
        image = derive_image(stack)
        prepared.append((year, asset_id, scene_count, image))

    tasks_path = out_dir / "tasks.json"
    previous = json.loads(tasks_path.read_text(encoding="utf-8")) if tasks_path.exists() else []
    for year, asset_id, scene_count, image in prepared:
        # Add a grid-footprint band before selecting the four independently
        # masked outputs; this preserves the complete contract grid extent.
        extent = (
            ee.Image.constant(0)
            .rename("grid_extent")
            .reproject(crs=grid["crs"], crsTransform=grid["transform"])
            .clip(region)
        )
        asset_image = extent.addBands(image).select(list(OUTPUT_BANDS))
        description = f"env_{year}_{version}"
        drive = ee.batch.Export.image.toDrive(
            image=asset_image.unmask(NODATA, sameFootprint=False),
            description=f"{description}_drive",
            folder=drive_folder,
            fileNamePrefix=f"env_{year}",
            region=region,
            crs=grid["crs"],
            crsTransform=grid["transform"],
            maxPixels=2e9,
            fileFormat="GeoTIFF",
            formatOptions={"noData": NODATA},
        )
        asset = ee.batch.Export.image.toAsset(
            image=asset_image,
            description=f"{description}_asset",
            assetId=asset_id,
            pyramidingPolicy={".default": "mean"},
            region=region,
            crs=grid["crs"],
            crsTransform=grid["transform"],
            maxPixels=2e9,
        )
        drive.start()
        asset.start()
        record = {
            "year": year, "version": version, "scene_count": scene_count,
            "asset_uri": asset_id, "drive_task_id": drive.id,
            "asset_task_id": asset.id, "status": "submitted",
            "submitted_utc": datetime.now(timezone.utc).isoformat(),
        }
        previous.append(record)
        tasks_path.write_text(json.dumps(previous, indent=2), encoding="utf-8")
        print(f"submitted {year}: {drive.id} / {asset.id}", flush=True)


def monitor(years: list[int], version: str) -> list[dict]:
    ids = task_ids(version, years)
    if not ids:
        raise RuntimeError(f"no recorded tasks for version={version}, years={years}")
    while True:
        statuses = ee.data.getTaskStatus(ids)
        for row in statuses:
            print(row.get("description"), row.get("state"), row.get("error_message", ""), flush=True)
        if all(row.get("state") in {"COMPLETED", "FAILED", "CANCELLED"} for row in statuses):
            path = ROOT / "results" / "thermal" / "tasks.json"
            records = json.loads(path.read_text(encoding="utf-8"))
            by_id = {row.get("id"): row for row in statuses}
            for record in records:
                for key in ("drive_task_id", "asset_task_id"):
                    status = by_id.get(record.get(key))
                    if status:
                        record[f"{key.removesuffix('_task_id')}_state"] = status.get("state")
                        if status.get("error_message"):
                            record[f"{key.removesuffix('_task_id')}_error"] = status["error_message"]
                states = [record.get("drive_state"), record.get("asset_state")]
                if all(state == "COMPLETED" for state in states):
                    record["status"] = "exports_completed"
                elif any(state in {"FAILED", "CANCELLED"} for state in states):
                    record["status"] = "export_failed"
            path.write_text(json.dumps(records, indent=2), encoding="utf-8")
            return statuses
        time.sleep(20)


def verify(years: list[int], version: str) -> list[dict]:
    grid = grid_contract()
    rows = []
    for year in years:
        namespace = {"pilot": "pilot/v1", "pilot2": "pilot/v2", "final": "final/v1"}[version]
        asset_id = f"projects/{PROJECT}/assets/thermal/{namespace}/env_{year}"
        info = ee.data.getAsset(asset_id)
        bands = info.get("bands", [])
        names = [band.get("id") for band in bands]
        first_grid = bands[0].get("grid", {}) if bands else {}
        dimensions = first_grid.get("dimensions", {})
        affine = first_grid.get("affineTransform", {})
        expected_affine = {
            "scaleX": grid["transform"][0], "shearX": grid["transform"][1],
            "translateX": grid["transform"][2], "shearY": grid["transform"][3],
            "scaleY": grid["transform"][4], "translateY": grid["transform"][5],
        }
        projection = ee.Image(asset_id).select("lst_c").projection().getInfo()
        ok = (
            names == list(OUTPUT_BANDS)
            and first_grid.get("crsCode") == grid["crs"]
            and dimensions == {"width": grid["width"], "height": grid["height"]}
            and projection.get("transform") == grid["transform"]
        )
        output = ee.Image(asset_id).select(list(OUTPUT_BANDS))
        region = region_for_grid(grid)
        binary_validity = output.mask().gt(0).unmask(0, sameFootprint=False)
        count_result = binary_validity.reduceRegion(
            reducer=ee.Reducer.sum().unweighted(), geometry=region, crs=grid["crs"],
            crsTransform=grid["transform"], maxPixels=2e9, tileScale=4,
        ).getInfo()
        total_pixels = grid["width"] * grid["height"]
        fractions = {name: float(count_result.get(name, 0)) / total_pixels for name in OUTPUT_BANDS}
        quantiles = output.reduceRegion(
            reducer=ee.Reducer.percentile([0, 2, 25, 50, 75, 98, 100]),
            geometry=region, crs=grid["crs"], crsTransform=grid["transform"],
            maxPixels=2e9, tileScale=4,
        ).getInfo()
        source, scene_count = source_stack(year, grid)
        qa_stats = source.select(["n_opt", "n_temp"]).reduceRegion(
            reducer=ee.Reducer.percentile([0, 50, 98, 100]),
            geometry=region, crs=grid["crs"], crsTransform=grid["transform"],
            maxPixels=2e9, tileScale=4,
        ).getInfo()
        rows.append({
            "year": year, "asset_uri": asset_id, "bands": names,
            "crs": first_grid.get("crsCode"), "dimensions": dimensions,
            "affine": affine, "projection": projection, "verified": bool(ok),
            "valid_fraction_by_band": fractions, "quantiles": quantiles,
            "source_scene_count": scene_count, "observation_count_quantiles": qa_stats,
        })
        if not ok:
            raise RuntimeError(f"asset grid/bands failed verification for {year}: {rows[-1]}")
        print("verified", year, json.dumps(rows[-1], sort_keys=True), flush=True)
    out_dir = ROOT / "results" / "thermal"
    (out_dir / f"validation_{version}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    if version == "final":
        import subprocess
        tasks = json.loads((out_dir / "tasks.json").read_text(encoding="utf-8"))
        current = {task["year"]: task for task in tasks if task["version"] == "final"}
        ids = [current[year][key] for year in years for key in ("drive_task_id", "asset_task_id")]
        states = ee.data.getTaskStatus(ids)
        if any(item.get("state") != "COMPLETED" for item in states):
            raise RuntimeError(f"Drive and EE asset tasks must complete before manifest promotion: {states}")
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        records = []
        for row in rows:
            task = current[row["year"]]
            valid_fraction = min(row["valid_fraction_by_band"].values())
            records.append({
                "product": "env", "year": row["year"], "scope": "final",
                "version": "final", "grid_id": grid["grid_id"], "crs": grid["crs"],
                "band_order": ",".join(OUTPUT_BANDS), "units": "degC,unitless,unitless,unitless",
                "nodata": NODATA, "valid_fraction": valid_fraction,
                "asset_uri": row["asset_uri"],
                "file_uri": f"drive://GIS_ENV/env_{row['year']}.tif",
                "relative_path": "", "commit": commit,
                "drive_task_id": task["drive_task_id"], "asset_task_id": task["asset_task_id"],
                "status": "ready",
            })
        import pandas as pd
        pd.DataFrame(records).to_csv(ROOT / "manifests" / "navya.csv", index=False)
        coverage_rows = []
        for row in rows:
            item = {"year": row["year"], "source_scene_count": row["source_scene_count"]}
            for band in OUTPUT_BANDS:
                item[f"valid_fraction_{band}"] = row["valid_fraction_by_band"][band]
                item.update({f"{band}_{key}": value for key, value in row["quantiles"].items()
                             if key.startswith(f"{band}_")})
            item.update({f"obs_{key}": value for key, value in row["observation_count_quantiles"].items()})
            coverage_rows.append(item)
        pd.DataFrame(coverage_rows).to_csv(out_dir / "coverage.csv", index=False)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, action="append", choices=YEARS)
    parser.add_argument("--years", choices=("all",))
    parser.add_argument("--version", choices=("pilot", "pilot2", "final"), required=True)
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--monitor", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    years = list(YEARS) if args.years == "all" else (args.year or [2020])
    ee.Initialize(project=PROJECT)
    if args.preflight:
        grid = grid_contract()
        for year in years:
            _, count = source_stack(year, grid)
            print(f"preflight {year}: {count} L2SP scenes", flush=True)
        return
    if args.submit:
        submit(years, args.version)
    if args.monitor:
        statuses = monitor(years, args.version)
        failed = [row for row in statuses if row.get("state") != "COMPLETED"]
        if failed:
            raise RuntimeError(f"export tasks did not complete: {failed}")
    if args.verify:
        verify(years, args.version)
    if not (args.submit or args.monitor or args.verify or args.preflight):
        parser.error("choose --submit, --monitor, --verify or --preflight")


if __name__ == "__main__":
    main()
