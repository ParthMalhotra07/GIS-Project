"""Rebuild Navya thermal statistics on the canonical shared pixel support."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

import ee
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gee.prep import shared_contract
from gee.thermal.derive_env import OUTPUT_BANDS
from gee.thermal.export_env import PROJECT, YEARS, grid_contract, region_for_grid
from gee.thermal import stats

INPUTS = ROOT / "manifests" / "navya_thermal_stats_v2.csv"
CANONICAL_CELLS = ROOT / "results" / "prep" / "shared_contract_v2" / "reconciliation_v2" / "corrected_cell_eligibility.csv"
RELEASE_ID = "navya_thermal_stats_v2_shared_contract_v2_lulc_v8"


def derive_environment(ee_api, stack):
    """Derive LST and un-clipped normalized ratios, preserving each mask."""
    def ratio(numerator, denominator, name):
        return (numerator.subtract(denominator).divide(numerator.add(denominator))
                .updateMask(numerator.add(denominator).neq(0)).rename(name).toFloat())

    red, nir = stack.select("red"), stack.select("nir")
    swir1, green = stack.select("swir1"), stack.select("green")
    return ee_api.Image.cat([
        stack.select("lst_k").subtract(273.15).rename("lst_c").toFloat(),
        ratio(nir, red, "ndvi"),
        ratio(swir1, nir, "ndbi"),
        ratio(green, nir, "ndwi"),
    ]).select(list(OUTPUT_BANDS))


def validate_asset(ee_api, asset_id: str, expected_bands: list[str], grid: dict) -> dict:
    info = ee_api.data.getAsset(asset_id)
    bands = info.get("bands", [])
    names = [band.get("id") for band in bands]
    if names != expected_bands:
        raise RuntimeError(f"{asset_id}: expected bands {expected_bands}, found {names}")
    raster_grid = bands[0].get("grid", {}) if bands else {}
    affine = raster_grid.get("affineTransform", {})
    expected_affine = {
        "scaleX": grid["transform"][0], "shearX": grid["transform"][1],
        "translateX": grid["transform"][2], "shearY": grid["transform"][3],
        "scaleY": grid["transform"][4], "translateY": grid["transform"][5],
    }
    observed = {key: affine.get(key, 0) for key in expected_affine}
    if (raster_grid.get("crsCode") != grid["crs"]
            or raster_grid.get("dimensions") != {"width": grid["width"], "height": grid["height"]}
            or observed != expected_affine):
        raise RuntimeError(f"{asset_id}: raster grid mismatch: {raster_grid}")
    return {"asset_id": asset_id, "bands": names, "crs": raster_grid["crsCode"],
            "dimensions": raster_grid["dimensions"], "affine": observed}


def _load_inputs(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    required = {"year", "source_release_id", "source_stack_asset", "lulc_release_id",
                "lulc_asset", "source_scene_count", "sensors", "start_inclusive", "end_exclusive",
                "source_producing_commit", "lulc_producing_commit"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"input manifest missing columns: {sorted(missing)}")
    if sorted(frame["year"].astype(int).tolist()) != sorted(YEARS):
        raise ValueError(f"input manifest must contain exactly the project years {YEARS}")
    if frame["year"].duplicated().any():
        raise ValueError("input manifest contains duplicate years")
    for row in frame.to_dict("records"):
        year = int(row["year"])
        if (row["source_release_id"] != "shared_contract_v2"
                or row["lulc_release_id"] != "lulc_v8"
                or row["start_inclusive"] != f"{year}-01-01"
                or row["end_exclusive"] != f"{year}-05-01"):
            raise ValueError(f"unsupported or mismatched release metadata for {year}")
    return frame.sort_values("year").reset_index(drop=True)


def _write_scene_evidence(out_dir: Path, inputs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    source_root = ROOT / "results" / "prep" / "shared_contract_v2"
    scenes = pd.read_csv(source_root / "scenes.csv")
    summary = pd.read_csv(source_root / "scene_summary.csv")
    scenes = scenes[(scenes["variant"] == "primary") & scenes["year"].isin(YEARS)].copy()
    summary = summary[(summary["variant"] == "primary") & summary["year"].isin(YEARS)].copy()
    expected_counts = {int(row.year): int(row.source_scene_count) for row in inputs.itertuples()}
    observed_counts = scenes.groupby("year").size().astype(int).to_dict()
    if observed_counts != expected_counts:
        raise RuntimeError(f"primary scene inventory count mismatch: {observed_counts} != {expected_counts}")
    sensor_names = {"LANDSAT_5": "LT05", "LANDSAT_8": "LC08", "LANDSAT_9": "LC09"}
    expected_sensors = {int(row.year): set(str(row.sensors).split("+")) for row in inputs.itertuples()}
    observed_sensors = {
        int(year): {sensor_names.get(value, value) for value in group["SPACECRAFT_ID"].dropna().unique()}
        for year, group in scenes.groupby("year")
    }
    if observed_sensors != expected_sensors:
        raise RuntimeError(f"primary scene sensors mismatch: {observed_sensors} != {expected_sensors}")
    if scenes["LANDSAT_PRODUCT_ID"].isna().any() or scenes["LANDSAT_PRODUCT_ID"].duplicated().any():
        raise RuntimeError("source scene product IDs must be present and unique")
    if summary.set_index("year")["scene_count"].astype(int).to_dict() != expected_counts:
        raise RuntimeError("primary scene summary counts disagree with the pinned input manifest")
    dates = pd.to_datetime(scenes["acquisition_utc"], utc=True)
    bounds = inputs.set_index("year")
    for year, scene_date in zip(scenes["year"].astype(int), dates):
        start = pd.Timestamp(bounds.loc[year, "start_inclusive"], tz="UTC")
        end = pd.Timestamp(bounds.loc[year, "end_exclusive"], tz="UTC")
        if not start <= scene_date < end:
            raise RuntimeError(f"source scene {scene_date} is outside the agreed window for {year}")
    scenes.to_csv(out_dir / "source_scenes.csv", index=False)
    summary.to_csv(out_dir / "source_scene_coverage.csv", index=False)
    return scenes, summary


def _check_cell_denominators(frame: pd.DataFrame, canonical_path: Path) -> dict:
    expected = pd.read_csv(canonical_path)
    expected = expected.rename(columns={"eligible_pixel_count": "eligible_pixels"})[["cell_id", "eligible_pixels"]]
    observed = frame[["cell_id", "eligible_pixels"]].copy()
    joined = expected.merge(observed, on="cell_id", how="outer", suffixes=("_expected", "_observed"), indicator=True)
    mismatch = joined[(joined["_merge"] != "both")
                      | (joined["eligible_pixels_expected"] != joined["eligible_pixels_observed"])]
    if len(expected) != 12320 or len(observed) != 12320 or not mismatch.empty:
        raise RuntimeError(f"canonical cell denominator mismatch: {len(mismatch)} rows differ")
    total = int(observed["eligible_pixels"].sum())
    if total != 1_202_707:
        raise RuntimeError(f"canonical eligible total must be 1202707, got {total}")
    return {"cells": int(len(observed)), "eligible_pixel_total": total, "cell_mismatches": 0}


def _coverage_from_cells(cells: pd.DataFrame, year: int) -> list[dict]:
    eligible = int(cells["eligible_pixels"].sum())
    joint = int(cells["joint_valid_pixels"].sum())
    rows = []
    for band in OUTPUT_BANDS:
        count = int(cells[f"{band}_valid_pixels"].sum())
        rows.append({"year": year, "band": band, "valid_pixels": count,
                     "eligible_pixels": eligible,
                     "valid_fraction_of_eligible": count / eligible if eligible else None})
    rows.append({"year": year, "band": "joint_all_environment_bands", "valid_pixels": joint,
                 "eligible_pixels": eligible,
                 "valid_fraction_of_eligible": joint / eligible if eligible else None})
    return rows


def _index_status(below_minus_one: int, above_plus_one: int) -> str:
    return "unreviewed_out_of_range" if below_minus_one or above_plus_one else "no_out_of_range_values_detected"


def _index_range_audit(ee_api, stack, env, grid: dict, geometry: dict, year: int,
                       band_valid_counts: dict[str, int]) -> list[dict]:
    eligible = shared_contract.ee_eligible(ee_api, grid, geometry)
    indices = ("ndvi", "ndbi", "ndwi")
    minmax = env.select(list(indices)).updateMask(eligible).reduceRegion(
        reducer=ee_api.Reducer.minMax(), geometry=region_for_grid(grid), crs=grid["crs"],
        crsTransform=grid["transform"], maxPixels=2e9, tileScale=4).getInfo()
    flags = []
    denominators = []
    operands = {
        "ndvi": ("nir", "red"), "ndbi": ("swir1", "nir"), "ndwi": ("green", "nir")
    }
    for name, (upper, lower) in operands.items():
        index = env.select(name)
        flags.append(index.lt(-1).rename(f"{name}_below").unmask(0, False))
        flags.append(index.gt(1).rename(f"{name}_above").unmask(0, False))
        den = stack.select(upper).add(stack.select(lower))
        valid_den = stack.select(upper).mask().gt(0).And(stack.select(lower).mask().gt(0)).And(den.neq(0))
        denominators.append(den.abs().updateMask(valid_den.And(eligible)).rename(f"{name}_abs_den"))
    outside = ee_api.Image.cat(flags).reduceRegion(
        reducer=ee_api.Reducer.sum().unweighted(), geometry=region_for_grid(grid), crs=grid["crs"],
        crsTransform=grid["transform"], maxPixels=2e9, tileScale=4).getInfo()
    minimum_denominator = ee_api.Image.cat(denominators).reduceRegion(
        reducer=ee_api.Reducer.min(), geometry=region_for_grid(grid), crs=grid["crs"],
        crsTransform=grid["transform"], maxPixels=2e9, tileScale=4).getInfo()
    rows = []
    for name in indices:
        below_count = int(outside.get(f"{name}_below", 0) or 0)
        above_count = int(outside.get(f"{name}_above", 0) or 0)
        rows.append({
            "year": year, "source_release_id": "shared_contract_v2", "band": name,
            "valid_pixels": int(band_valid_counts[name]),
            "minimum_raw_value": minmax.get(f"{name}_min"),
            "maximum_raw_value": minmax.get(f"{name}_max"),
            "below_minus_one_pixels": below_count, "above_plus_one_pixels": above_count,
            "minimum_nonzero_absolute_reflectance_sum": minimum_denominator.get(f"{name}_abs_den"),
            "status": _index_status(below_count, above_count),
            "action": "preserve raw values; review if outside [-1,1]; do not clip automatically",
        })
    return rows


def validate_release_tables(out_dir: Path, canonical_path: Path = CANONICAL_CELLS) -> dict:
    cell_summaries = {}
    for year in YEARS:
        frame = pd.read_csv(out_dir / f"cell_stats_{year}.csv")
        denominator = _check_cell_denominators(frame, canonical_path)
        if frame["cell_id"].duplicated().any():
            raise RuntimeError(f"duplicate cell IDs in {year} output")
        if not frame["retained"].equals(
                (frame["eligible_pixels"].gt(0) & frame["valid_fraction"].ge(0.5)).rename("retained")):
            raise RuntimeError(f"retained-cell threshold failed for {year}")
        for band in OUTPUT_BANDS:
            count = frame[f"{band}_valid_pixels"]
            if (count.lt(0) | count.gt(frame["eligible_pixels"])).any():
                raise RuntimeError(f"{band} valid counts exceed eligible support for {year}")
        if (frame["joint_valid_pixels"] > frame[[f"{band}_valid_pixels" for band in OUTPUT_BANDS]].min(axis=1)).any():
            raise RuntimeError(f"joint validity exceeds a per-band count for {year}")
        if frame.loc[frame["retained"], [f"{band}_mean" for band in OUTPUT_BANDS]].isna().any().any():
            raise RuntimeError(f"retained cells have missing joint means for {year}")
        cell_summaries[str(year)] = {
            **denominator,
            "joint_valid_pixels": int(frame["joint_valid_pixels"].sum()),
            "retained_cells": int(frame["retained"].sum()),
        }
    classes = pd.read_csv(out_dir / "class_stats.csv")
    if set(classes["year"].astype(int)) != set(YEARS) or len(classes) != len(YEARS) * 4:
        raise RuntimeError("class statistics must have four class rows for each of the five years")
    if not set(classes["class_id"].astype(int)).issubset({1, 2, 3, 4}):
        raise RuntimeError("class statistics contain an invalid class code")
    if (classes["n_valid"] < 0).any():
        raise RuntimeError("class sample counts cannot be negative")
    if (classes.loc[classes["n_valid"].eq(0), ["mean_c", "median_c", "sd_c"]].notna()).any().any():
        raise RuntimeError("zero-support class statistics must be undefined, not zero")
    for year in YEARS:
        year_classes = classes[classes["year"].astype(int) == year]
        if year_classes["class_id"].duplicated().any() or int(year_classes["n_valid"].sum()) > 1_202_707:
            raise RuntimeError(f"invalid or overlapping class support for {year}")
        expected_area = year_classes["n_valid"] * 900 / 1_000_000
        if not np.allclose(year_classes["area_km2"], expected_area, rtol=0, atol=1e-12):
            raise RuntimeError(f"class area does not match valid pixel support for {year}")
    index_audit = pd.read_csv(out_dir / "index_range_audit.csv")
    if len(index_audit) != len(YEARS) * 3 or index_audit.duplicated(["year", "band"]).any():
        raise RuntimeError("index range audit must contain one row per year and normalized index")
    if index_audit[["minimum_raw_value", "maximum_raw_value",
                    "minimum_nonzero_absolute_reflectance_sum"]].isna().any().any():
        raise RuntimeError("index range audit is missing raw extrema or denominator evidence")
    if (index_audit["minimum_nonzero_absolute_reflectance_sum"] <= 0).any():
        raise RuntimeError("index range audit denominator minima must be positive nonzero sums")
    expected_status = index_audit.apply(
        lambda row: _index_status(int(row["below_minus_one_pixels"]), int(row["above_plus_one_pixels"])), axis=1)
    if not index_audit["status"].equals(expected_status.rename("status")):
        raise RuntimeError("index range audit status does not match out-of-range pixel counts")
    return {"status": "passed", "cell_support_by_year": cell_summaries,
            "class_rows": int(len(classes)), "years": list(YEARS),
            "class_ids": [1, 2, 3, 4],
            "index_range_rows": int(len(index_audit)),
            "out_of_range_index_pixels": int(index_audit["below_minus_one_pixels"].sum()
                                               + index_audit["above_plus_one_pixels"].sum())}


def run(out_dir: Path, inputs_path: Path = INPUTS) -> dict:
    inputs = _load_inputs(inputs_path)
    if out_dir.exists():
        existing = {path.name for path in out_dir.iterdir()}
        if existing != {"inputs.csv"} or (out_dir / "inputs.csv").read_bytes() != inputs_path.read_bytes():
            raise FileExistsError(f"refusing to overwrite nonempty or unrelated release: {out_dir}")
        print(f"resuming own preflight-only directory: {out_dir}", flush=True)
    grid = grid_contract()
    grid_data, geometry = shared_contract.load(ROOT)
    if any(grid[key] != grid_data[key] for key in ("grid_id", "crs", "width", "height", "transform")):
        raise RuntimeError("thermal and shared producer grid contracts disagree")

    ee.Initialize(project=PROJECT)
    asset_checks = []
    for row in inputs.to_dict("records"):
        asset_checks.append({
            "year": int(row["year"]),
            "stack": validate_asset(ee, row["source_stack_asset"],
                                     ["blue", "green", "red", "nir", "swir1", "swir2", "lst_k"], grid),
            "lulc": validate_asset(ee, row["lulc_asset"], ["class_id"], grid),
        })

    if not out_dir.exists():
        out_dir.mkdir(parents=True, exist_ok=False)
        (out_dir / "inputs.csv").write_bytes(inputs_path.read_bytes())
    source_scenes, source_scene_coverage = _write_scene_evidence(out_dir, inputs)
    cell_frames, regression_rows, corr_frames, class_rows, contrasts, coverage, range_audit = [], [], [], [], [], [], []
    input_records = {int(row["year"]): row for row in inputs.to_dict("records")}
    for year in YEARS:
        row = input_records[year]
        stack = ee.Image(row["source_stack_asset"]).select(["blue", "green", "red", "nir", "swir1", "swir2", "lst_k"])
        env = derive_environment(ee, stack)
        cells = stats._real_cell_stats(ee, env, year, grid, None, out_dir)
        if year == YEARS[0]:
            denominator_check = _check_cell_denominators(cells, CANONICAL_CELLS)
        else:
            _check_cell_denominators(cells, CANONICAL_CELLS)
        cells.to_csv(out_dir / f"cell_stats_{year}.csv", index=False)
        cell_frames.append(cells)
        coverage.extend(_coverage_from_cells(cells, year))
        range_audit.extend(_index_range_audit(
            ee, stack, env, grid, geometry, year,
            {name: int(cells[f"{name}_valid_pixels"].sum()) for name in ("ndvi", "ndbi", "ndwi")},
        ))

        diagnostics, corr, predictor_corr, residual = stats.fit_relationships(cells)
        joint = cells[cells["retained"]].dropna(subset=[f"{band}_mean" for band in OUTPUT_BANDS])
        diagnostics["moran_i_residuals"] = stats.moran_i_residuals(joint, residual)
        diagnostics["year"] = year
        coefficients = diagnostics.pop("coefficients")
        for name in ("ndvi", "ndbi", "ndwi"):
            diagnostics[f"{name}_coefficient"] = coefficients[name]
        diagnostics["single_index_fits"] = json.dumps(diagnostics["single_index_fits"], sort_keys=True)
        regression_rows.append(diagnostics)
        corr.insert(0, "year", year)
        corr_frames.append(corr)
        predictor_corr.to_csv(out_dir / f"predictor_correlations_{year}.csv")

        class_stats, contrast = stats._real_class_stats(ee, env, row["lulc_asset"], year, grid)
        class_rows.extend(class_stats)
        contrasts.append(contrast)
        print(f"completed reconciled thermal statistics for {year}", flush=True)

    cells_path = pd.concat(cell_frames, ignore_index=True)
    cells_path.to_csv(out_dir / "cell_stats_all_years.csv", index=False)
    pd.concat(corr_frames, ignore_index=True).to_csv(out_dir / "correlations.csv", index=False)
    pd.DataFrame(regression_rows).to_csv(out_dir / "regression.csv", index=False)
    pd.DataFrame(class_rows).to_csv(out_dir / "class_stats.csv", index=False)
    pd.DataFrame(contrasts).to_csv(out_dir / "contrast.csv", index=False)
    pd.DataFrame(coverage).to_csv(out_dir / "coverage_by_band.csv", index=False)
    pd.DataFrame(range_audit).to_csv(out_dir / "index_range_audit.csv", index=False)
    stats.make_plots({year: cells for year, cells in zip(YEARS, cell_frames)}, out_dir)
    output_validation = validate_release_tables(out_dir)

    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout.strip()
    metadata = {
        "release_id": RELEASE_ID, "status": "complete", "is_fixture": False,
        "producing_commit": commit, "created_utc": datetime.now(timezone.utc).isoformat(),
        "grid": {key: grid[key] for key in ("grid_id", "crs", "width", "height", "transform")},
        "aoi_hash": shared_contract.sha256(ROOT / grid_data["aoi_path"]),
        "source_contract_version": "shared_contract_v2",
        "eligible_denominator_reconciliation": denominator_check,
        "historical_eligibility_reconciliation": {
            "archived_total_per_year": 1_202_711,
            "corrected_total_per_year": 1_202_707,
            "archived_minus_corrected_per_year": 4,
            "differing_cells_per_year": 46,
            "absolute_cell_difference_per_year": 230,
            "evidence": "results/prep/shared_contract_v2/reconciliation_v2/root_cause.json",
        },
        "output_validation": output_validation,
        "retained_cell_rule": "joint validity of lst_c/ndvi/ndbi/ndwi >= 50% of canonical eligible pixel centres",
        "class_temperature_support": "canonical eligible centres AND valid LST AND valid LULC class code 1..4",
        "thermal_independence_note": "30 m output sampling grid does not imply independent 30 m thermal detail",
        "independent_reference_status": "not_evaluated; LULC v8 spectral-label accuracy is development-only",
        "replaces_archived_outputs": "results/thermal/cell_stats_YYYY.csv, class_stats.csv, regression.csv and related v1 tables remain unchanged",
        "comparison_caveat": "Differences from archived tables reflect shared_contract_v2 environmental inputs, lulc_v8 class inputs, and corrected pixel support; they are not attributable to the denominator change alone.",
        "source_scene_inventory": "source_scenes.csv",
        "source_scene_coverage": "source_scene_coverage.csv",
        "index_range_audit": "index_range_audit.csv",
        "index_range_audit_commit": commit,
        "inputs": [{key: row[key] for key in row} for row in inputs.to_dict("records")],
        "asset_grid_checks": asset_checks,
    }
    (out_dir / "release.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    class_frame = pd.DataFrame(class_rows)
    regression_frame = pd.DataFrame(regression_rows)
    out_of_range_total = sum(row["below_minus_one_pixels"] + row["above_plus_one_pixels"]
                             for row in range_audit)
    lines = [
        f"# Navya thermal statistics: {RELEASE_ID}", "",
        "This is a regenerated, versioned release. Earlier thermal tables and manifests are preserved.", "",
        "## Inputs and support", "",
        "Annual environmental values are derived from the verified Dayal `shared_contract_v2` Landsat C2 L2 stack; "
        "class-temperature summaries use Parth's `lulc_v8` class assets. Inputs use January 1 inclusive through "
        "May 1 exclusive. Each cell uses its full aligned 300 m square and the shared binary 30 m centre predicate; "
        "no vector AOI intersection is used as a second pixel-inclusion rule. `source_scenes.csv` records all source "
        "scene IDs and acquisition dates; `source_scene_coverage.csv` records actual counts by month. The 2010 "
        "window contains no April scenes and was not widened.", "",
        "The common-support regression means use pixels valid in all four environmental bands. Cells are retained "
        "at the historic 50% joint-validity threshold relative to each cell's actual eligible-centre count. "
        "Class temperature denominators use each class's valid LST and LULC support within the canonical AOI.", "",
        "Compared with the preserved archived outputs, this rerun uses Dayal's `shared_contract_v2` environmental "
        "stacks and Parth's `lulc_v8` maps. In 2025 the primary environmental composite includes Landsat 8 and 9. "
        "Therefore differences from the archive reflect changed inputs as well as corrected support; they must not "
        "be attributed to the denominator correction alone.", "",
        f"Denominator verification compared all {denominator_check['cells']:,} cells against Dayal's corrected table: "
        f"{denominator_check['eligible_pixel_total']:,} eligible centres, {denominator_check['cell_mismatches']} mismatches.", "",
        "The archived tables counted 1,202,711 eligible centres per year. Dayal measured 46 differing cells per year, "
        "net +4 and absolute cell difference 230. These tables use the corrected count.", "",
        "A 30 m output grid does not imply independent 30 m thermal detail. LULC independent reference accuracy "
        "remains not evaluated; class-dependent results inherit the LULC release's reference limitations.", "",
        "## Yearly coverage", "",
        "See `coverage_by_band.csv` for per-year valid support by band and the common joint support. "
        "`index_range_audit.csv` preserves the raw NDVI/NDBI/NDWI extrema, counts out-of-range values, and "
        "records the smallest nonzero reflectance sum; flagged values are requests for review and are never clipped.", "",
        f"The five-composite audit found {out_of_range_total:,} NDVI/NDBI/NDWI pixels outside [-1,1]. "
        "All raw index values are retained; the minimum nonzero reflectance sum for each index/year is listed in "
        "`index_range_audit.csv` for denominator review.", "",
        "## Retained cells and model fit", "",
        "| Year | Retained cells | Total cells | R² | Moran's I |", "|---:|---:|---:|---:|---:|",
    ]
    for row in regression_frame.to_dict("records"):
        lines.append(f"| {int(row['year'])} | {int(row['n_cells'])} | {int(row['n_cells_total'])} | "
                     f"{row['r2']:.4f} | {row['moran_i_residuals']:.4f} |")
    lines += ["", "## Class-temperature statistics", "",
              "See `class_stats.csv` and `contrast.csv`; missing class support is represented as NA, never zero.", ""]
    lines += [f"- {int(row['year'])}: {row['class_name']} ({int(row['class_id'])}), "
              f"{int(row['n_valid'])} valid pixels, {row['area_km2']:.4f} km², mean "
              f"{'NA' if pd.isna(row['mean_c']) else f'{row['mean_c']:.3f}'} °C"
              for row in class_frame.to_dict("records")]
    (out_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")

    manifest_rows = []
    for row in inputs.to_dict("records"):
        year = int(row["year"])
        manifest_rows.append({
            "product": "thermal_statistics", "year": year, "scope": "final",
            "version": RELEASE_ID, "grid_id": grid["grid_id"], "crs": grid["crs"],
            "source_release_id": row["source_release_id"], "lulc_release_id": row["lulc_release_id"],
            "source_stack_asset": row["source_stack_asset"], "lulc_asset": row["lulc_asset"],
            "source_scene_count": int(row["source_scene_count"]), "sensors": row["sensors"],
            "start_inclusive": row["start_inclusive"], "end_exclusive": row["end_exclusive"],
            "eligible_centres": denominator_check["eligible_pixel_total"],
            "cell_stats_path": f"results/thermal/release/{RELEASE_ID}/cell_stats_{year}.csv",
            "class_stats_path": f"results/thermal/release/{RELEASE_ID}/class_stats.csv",
            "index_range_audit_path": f"results/thermal/release/{RELEASE_ID}/index_range_audit.csv",
            "producing_commit": commit, "status": "complete_independent_reference_not_evaluated",
            "historical_eligible_total_per_year": 1_202_711,
            "corrected_eligible_total_per_year": 1_202_707,
            "historical_mismatching_cells_per_year": 46,
        })
    pd.DataFrame(manifest_rows).to_csv(out_dir / "manifest.csv", index=False)
    (out_dir / "HANDOFF.md").write_text(
        f"# Thermal statistics rerun handoff\n\nRelease: `{RELEASE_ID}`\n\n"
        "The archived Navya tables were not regenerated by Dayal. This release reruns the five-year thermal cell, "
        "regression, and class-temperature statistics on the canonical eligible-centre support. It uses Dayal "
        "`shared_contract_v2` stack assets and Parth `lulc_v8` class assets.\n\n"
        "- All five years contain the exact 12,320 aligned cells; each year reconciles to 1,202,707 eligible "
        "30 m centres with zero cell mismatches. The archived denominator was 1,202,711/year; Dayal measured "
        "46 differing cells, net +4 and absolute difference 230 per year.\n"
        "- The historic 50% joint-validity rule is retained for cell regression. Per-band and joint valid counts "
        "are in `coverage_by_band.csv`.\n"
        "- `index_range_audit.csv` records raw normalized-index extrema, out-of-range sample counts, and the minimum "
        f"nonzero reflectance sum. This run found {out_of_range_total:,} pixels outside [-1,1]; it flags values for "
        "review and never clips them.\n"
        "- Class-temperature summaries use canonical eligible centres intersected with valid LST and valid class "
        "codes. Empty class support is NA.\n"
        "- Primary scene IDs/dates and monthly coverage are in `source_scenes.csv` and `source_scene_coverage.csv`. "
        "The fixed Jan 1–May 1 window has no April 2010 scenes; it was not widened.\n"
        "- Historical tables remain unchanged. Differences from those tables include new source releases and "
        "corrected support, not only the denominator change.\n"
        "- LULC independent reference accuracy remains not evaluated. A 30 m raster grid does not imply "
        "independent 30 m thermal detail.\n\n"
        "Pulkit can consume the new tables from this release path; no EE assets were created by this rerun. "
        "The input source asset IDs and producing commits are listed in `inputs.csv` and `release.json`.\n",
        encoding="utf-8")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, default=INPUTS)
    args = parser.parse_args()
    print(json.dumps(run(args.output, args.inputs), indent=2), flush=True)


if __name__ == "__main__":
    main()
