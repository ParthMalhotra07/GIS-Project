"""Fixture and Earth Engine statistics for Navya's thermal workstream."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gee.thermal.derive_env import NODATA, OUTPUT_BANDS
from gee.thermal.export_env import PROJECT, YEARS, grid_contract, region_for_grid
from gee.prep import shared_contract
from gee.prep.eligibility import full_cells

OUT = ROOT / "results" / "thermal"
CLASS_LABELS = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}


def valid_band(array: np.ndarray, nodata: float = float(NODATA)) -> np.ndarray:
    arr = np.asarray(array, dtype=float)
    return np.isfinite(arr) & (arr != nodata)


def aggregate_cells(env: dict[str, np.ndarray], eligible: np.ndarray, *, cell_pixels: int = 10,
                    threshold: float = 0.5, nodata: float = float(NODATA)) -> pd.DataFrame:
    """Aggregate jointly valid pixels to deterministic, origin-aligned cells."""
    shape = np.asarray(env["lst_c"]).shape
    if any(np.asarray(env[name]).shape != shape for name in OUTPUT_BANDS):
        raise ValueError("all environmental bands must have the same shape")
    eligible = np.asarray(eligible, dtype=bool)
    if eligible.shape != shape:
        raise ValueError("eligible mask must match environmental raster shape")
    joint = eligible.copy()
    for name in OUTPUT_BANDS:
        joint &= valid_band(env[name], nodata)
    rows = []
    for row in range((shape[0] + cell_pixels - 1) // cell_pixels):
        for col in range((shape[1] + cell_pixels - 1) // cell_pixels):
            ys = slice(row * cell_pixels, min((row + 1) * cell_pixels, shape[0]))
            xs = slice(col * cell_pixels, min((col + 1) * cell_pixels, shape[1]))
            n_eligible = int(eligible[ys, xs].sum())
            valid = joint[ys, xs]
            n_valid = int(valid.sum())
            fraction = n_valid / n_eligible if n_eligible else np.nan
            item = {
                "cell_id": f"r{row:03d}_c{col:03d}", "row": row, "col": col,
                "eligible_pixels": n_eligible, "joint_valid_pixels": n_valid,
                "valid_fraction": fraction,
                "retained": bool(n_eligible and fraction >= threshold),
            }
            for name in OUTPUT_BANDS:
                item[f"{name}_mean"] = (
                    float(np.asarray(env[name])[ys, xs][valid].mean())
                    if item["retained"] else np.nan
                )
            rows.append(item)
    return pd.DataFrame(rows)


def class_temperature_stats(lst_c: np.ndarray, lulc: np.ndarray, *, pixel_size_m: float = 30,
                             nodata: float = float(NODATA)) -> tuple[pd.DataFrame, pd.DataFrame]:
    lst, classes = np.asarray(lst_c, dtype=float), np.asarray(lulc)
    if lst.shape != classes.shape:
        raise ValueError("LST and LULC rasters must have identical dimensions")
    area_per_pixel = pixel_size_m * pixel_size_m / 1_000_000
    rows = []
    for class_id, label in CLASS_LABELS.items():
        vals = lst[valid_band(lst, nodata) & (classes == class_id)]
        rows.append({
            "class_id": class_id, "class_name": label, "n_valid": int(vals.size),
            "area_km2": float(vals.size * area_per_pixel),
            "mean_c": float(vals.mean()) if vals.size else np.nan,
            "median_c": float(np.median(vals)) if vals.size else np.nan,
            "sd_c": float(vals.std(ddof=1)) if vals.size > 1 else (0.0 if vals.size else np.nan),
        })
    frame = pd.DataFrame(rows).set_index("class_id")
    built, veg = frame.loc[1], frame.loc[2]
    contrast = pd.DataFrame([{
        "built_up_mean_c": built["mean_c"], "vegetation_mean_c": veg["mean_c"],
        "built_up_valid_km2": built["area_km2"], "vegetation_valid_km2": veg["area_km2"],
        "built_up_minus_vegetation_c": (
            built["mean_c"] - veg["mean_c"]
            if pd.notna(built["mean_c"]) and pd.notna(veg["mean_c"]) else np.nan
        ),
    }])
    return frame.reset_index(), contrast


def fit_relationships(cells: pd.DataFrame) -> tuple[dict, pd.DataFrame, pd.DataFrame, np.ndarray]:
    predictors = ["ndvi", "ndbi", "ndwi"]
    data = cells[cells["retained"]].dropna(subset=[f"{b}_mean" for b in OUTPUT_BANDS])
    if len(data) < 4:
        raise ValueError("at least four retained cells are required for regression")
    y = data["lst_c_mean"].to_numpy(float)
    X = data[[f"{name}_mean" for name in predictors]].to_numpy(float)
    design = np.column_stack([np.ones(len(X)), X])
    beta, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    residual = y - design @ beta
    ss_res, ss_tot = float(np.sum(residual**2)), float(np.sum((y - y.mean())**2))
    r2 = 1 - ss_res / ss_tot if ss_tot else np.nan
    correlations = []
    for name in predictors:
        r, p = scipy_stats.pearsonr(y, data[f"{name}_mean"].to_numpy(float))
        correlations.append({"index": name, "pearson_r": float(r), "p_value": float(p), "n_cells": len(data)})
    predictor_corr = data[[f"{name}_mean" for name in predictors]].corr()
    max_corr = float(predictor_corr.where(~np.eye(3, dtype=bool)).abs().max().max())
    condition = float(np.linalg.cond(design))
    single = {}
    if max_corr >= 0.8 or condition >= 30 or rank < design.shape[1]:
        for name in predictors:
            x = data[f"{name}_mean"].to_numpy(float)
            one = np.column_stack([np.ones(len(x)), x])
            b, *_ = np.linalg.lstsq(one, y, rcond=None)
            resid = y - one @ b
            single[name] = {"intercept": float(b[0]), "slope": float(b[1]),
                            "r2": float(1 - np.sum(resid**2) / ss_tot) if ss_tot else None}
    diagnostics = {
        "n_cells": int(len(data)),
        "n_cells_total": int(len(cells)),
        "n_cells_with_eligible_pixels": int((cells["eligible_pixels"] > 0).sum())
        if "eligible_pixels" in cells else int(len(cells)),
        "n_cells_retained": int(cells["retained"].sum()),
        "n_cells_excluded_below_threshold": int(((cells["eligible_pixels"] > 0) & ~cells["retained"]).sum())
        if "eligible_pixels" in cells else int((~cells["retained"]).sum()),
        "intercept": float(beta[0]),
        "coefficients": {name: float(value) for name, value in zip(predictors, beta[1:])},
        "r2": float(r2), "rank": int(rank), "condition_number": condition,
        "max_abs_predictor_correlation": max_corr,
        "residual_mean": float(residual.mean()), "residual_sd": float(residual.std(ddof=1)),
        "residual_median": float(np.median(residual)),
        "residual_skew": float(scipy_stats.skew(residual, bias=False)),
        "residual_excess_kurtosis": float(scipy_stats.kurtosis(residual, bias=False)),
        "residual_normality_p": float(scipy_stats.normaltest(residual).pvalue) if len(residual) >= 8 else None,
        "single_index_fits": single,
    }
    return diagnostics, pd.DataFrame(correlations), predictor_corr, residual


def moran_i_residuals(cells: pd.DataFrame, residuals: np.ndarray) -> float | None:
    """Rook-neighbor Moran's I for retained cells on a regular lattice."""
    data = cells[cells["retained"]].copy()
    if len(data) != len(residuals) or len(data) < 2:
        return None
    data["resid"] = residuals
    vals = {(int(r.row), int(r.col)): float(r.resid) for r in data.itertuples()}
    center = float(np.mean(residuals))
    numerator, weights = 0.0, 0
    for (row, col), value in vals.items():
        for neighbor in ((row + 1, col), (row, col + 1)):
            if neighbor in vals:
                numerator += 2 * (value - center) * (vals[neighbor] - center)
                weights += 2
    denominator = sum((v - center) ** 2 for v in vals.values())
    return float(len(vals) * numerator / (weights * denominator)) if weights and denominator else None


def make_plots(year_frames: dict[int, pd.DataFrame], out_dir: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out_dir.mkdir(parents=True, exist_ok=True)
    for year, cells in year_frames.items():
        data = cells[cells["retained"]]
        fig, axes = plt.subplots(1, 3, figsize=(13, 4), constrained_layout=True)
        for ax, name, color in zip(axes, ("ndvi", "ndbi", "ndwi"), ("#348a58", "#bc6c25", "#3878a6")):
            ax.scatter(data[f"{name}_mean"], data["lst_c_mean"], s=12, alpha=0.55, color=color, edgecolors="none")
            ax.set(xlabel=name.upper(), ylabel="LST (°C)", title=f"{year}: LST vs {name.upper()}")
            ax.grid(alpha=0.2)
        fig.savefig(out_dir / f"scatter_{year}.png", dpi=180)
        plt.close(fig)
    for name in ("ndvi", "ndbi", "ndwi", "lst_c"):
        fig, ax = plt.subplots(figsize=(9, 5), constrained_layout=True)
        labels, values = [], []
        for year, cells in year_frames.items():
            vals = cells.loc[cells["retained"], f"{name}_mean"].dropna().to_numpy()
            if vals.size:
                labels.append(str(year))
                values.append(vals)
        if values:
            ax.boxplot(values, tick_labels=labels, showfliers=False)
        ax.set(title=f"300 m cell means: {name.upper()}", xlabel="Year",
               ylabel="LST (°C)" if name == "lst_c" else name.upper())
        ax.grid(axis="y", alpha=0.2)
        fig.savefig(out_dir / f"comparison_{name}.png", dpi=180)
        plt.close(fig)


def run_fixture(out_dir: Path = OUT / "fixture") -> dict:
    rng = np.random.default_rng(42)
    ndvi, ndbi, ndwi = (rng.uniform(a, b, (40, 40)) for a, b in ((0.1, 0.7), (-0.2, 0.4), (-0.8, 0.2)))
    lst = 30 + 5 * ndvi + 2 * ndbi - 1.5 * ndwi + rng.normal(0, 0.3, (40, 40))
    eligible = np.ones((40, 40), dtype=bool)
    env = {"lst_c": lst, "ndvi": ndvi, "ndbi": ndbi, "ndwi": ndwi}
    cells = aggregate_cells(env, eligible)
    diagnostics, corr, predictor_corr, residual = fit_relationships(cells)
    diagnostics["moran_i_residuals"] = moran_i_residuals(cells[cells["retained"]], residual)
    class_map = np.tile(np.repeat([1, 2, 3, 4], 10), (40, 1))
    class_stats, contrast = class_temperature_stats(lst, class_map)
    out_dir.mkdir(parents=True, exist_ok=True)
    cells.to_csv(out_dir / "cell_stats_fixture.csv", index=False)
    corr.to_csv(out_dir / "correlations_fixture.csv", index=False)
    predictor_corr.to_csv(out_dir / "predictor_correlations_fixture.csv")
    class_stats.to_csv(out_dir / "class_stats_fixture.csv", index=False)
    contrast.to_csv(out_dir / "contrast_fixture.csv", index=False)
    (out_dir / "regression_fixture.json").write_text(json.dumps(diagnostics, indent=2), encoding="utf-8")
    make_plots({2020: cells}, out_dir)
    return diagnostics


def _load_aoi(ee: Any) -> Any:
    geojson = json.loads((ROOT / "config" / "aoi.geojson").read_text(encoding="utf-8"))
    if geojson.get("type") == "FeatureCollection":
        return ee.FeatureCollection(geojson).geometry()
    if geojson.get("type") == "Feature":
        return ee.Geometry(geojson["geometry"])
    return ee.Geometry(geojson)


def _server_cells(ee: Any, grid: dict, cell_pixels: int = 10) -> Any:
    data_dir = Path(os.environ.get("GIS_DATA_DIR", ROOT / "GIS_DATA_DIR"))
    gpkg = data_dir / "cells.gpkg"
    if gpkg.exists():
        import geopandas as gpd
        from shapely.geometry import mapping

        source = gpd.read_file(gpkg)
        if source.crs is None or source.crs.to_epsg() != 32643:
            raise ValueError(f"cells.gpkg must use EPSG:32643, got {source.crs}")
        if "cell_id" not in source.columns:
            raise ValueError("cells.gpkg must include a stable cell_id column")
        features = []
        for record in source.itertuples(index=False):
            geom = getattr(record, "geometry")
            cell_id = str(getattr(record, "cell_id"))
            if cell_id.startswith("r") and "_c" in cell_id:
                row, col = (int(x) for x in cell_id[1:].split("_c", 1))
            else:
                raise ValueError(f"cell_id must use rNNN_cNNN format: {cell_id}")
            features.append(ee.Feature(
                ee.Geometry(mapping(geom), proj=ee.Projection(grid["crs"]), geodesic=False),
                {"cell_id": cell_id, "row": row, "col": col},
            ))
        print(f"Using {len(features)} fixed cells from {gpkg}")
        return ee.FeatureCollection(features)

    nrows, ncols = grid["height"] // cell_pixels, grid["width"] // cell_pixels
    cell_m, x0, y0 = 30 * cell_pixels, grid["transform"][2], grid["transform"][5]

    def make_row(row: Any) -> Any:
        def make_cell(col: Any) -> Any:
            x = ee.Number(x0).add(ee.Number(col).multiply(cell_m))
            north = ee.Number(y0).subtract(ee.Number(row).multiply(cell_m))
            geom = ee.Geometry.Rectangle(
                [x, north.subtract(cell_m), x.add(cell_m), north],
                proj=ee.Projection(grid["crs"]), geodesic=False,
            )
            cell_id = ee.String("r").cat(ee.Number(row).format("%03d")).cat("_c").cat(ee.Number(col).format("%03d"))
            return ee.Feature(geom, {"row": row, "col": col, "cell_id": cell_id})
        return ee.List.sequence(0, ncols - 1).map(make_cell)
    return ee.FeatureCollection(ee.List.sequence(0, nrows - 1).map(make_row).flatten())


def _download_fc(fc: Any, selectors: list[str], path: Path) -> None:
    import requests
    url = fc.getDownloadURL(filetype="csv", selectors=selectors)
    response = requests.get(url, timeout=240)
    response.raise_for_status()
    path.write_bytes(response.content)


def _real_cell_stats(ee: Any, env: Any, year: int, grid: dict, cells: Any, out_dir: Path) -> pd.DataFrame:
    _, aoi_geometry = shared_contract.load(ROOT)
    eligible = shared_contract.ee_eligible(ee, grid, aoi_geometry).unmask(0, sameFootprint=False)
    joint = env.mask().reduce(ee.Reducer.min()).gt(0).And(eligible).rename("joint")
    joint_n = eligible.multiply(0).add(1).rename("joint_n").updateMask(joint).unmask(0, sameFootprint=False)
    image = env.updateMask(joint).addBands(eligible).addBands(joint_n)
    reducer = ee.Reducer.mean().combine(ee.Reducer.sum(), sharedInputs=True).unweighted()
    # Preserve each source band’s own count while retaining common-support means
    # for the existing multivariate regression.
    independent_counts = []
    for name in OUTPUT_BANDS:
        valid = env.select(name).mask().gt(0).And(eligible).rename(f"{name}_valid")
        independent_counts.append(valid.unmask(0, sameFootprint=False))
    image = image.addBands(ee.Image.cat(independent_counts))
    reduced = image.reduceRegions(collection=full_cells(ee, grid), reducer=reducer, crs=grid["crs"],
                                  crsTransform=grid["transform"], tileScale=4)
    features = reduced.map(lambda f: f.set(
        "eligible_pixels", f.get("eligible_sum"),
    ).set("joint_valid_pixels", f.get("joint_n_sum")).set(
        "valid_fraction", ee.Number(f.get("joint_n_sum")).divide(ee.Number(f.get("eligible_sum")).max(1))
    ))
    selectors = ["cell_id", "cell_row", "cell_col", "eligible_pixels", "joint_valid_pixels", "valid_fraction"]
    selectors += [f"{name}_valid_sum" for name in OUTPUT_BANDS]
    selectors += [f"{name}_mean" for name in OUTPUT_BANDS]
    path = out_dir / f"cell_stats_{year}.csv"
    _download_fc(features, selectors, path)
    frame = pd.read_csv(path)
    frame = frame.rename(columns={"cell_row": "row", "cell_col": "col"})
    frame["eligible_pixels"] = frame["eligible_pixels"].fillna(0).astype(int)
    frame["joint_valid_pixels"] = frame["joint_valid_pixels"].fillna(0).astype(int)
    for name in OUTPUT_BANDS:
        frame[f"{name}_valid_pixels"] = frame.pop(f"{name}_valid_sum").fillna(0).astype(int)
    frame["valid_fraction"] = frame["valid_fraction"].fillna(0)
    frame["retained"] = (frame["eligible_pixels"] > 0) & (frame["valid_fraction"] >= 0.5)
    frame.loc[~frame["retained"], [f"{name}_mean" for name in OUTPUT_BANDS]] = np.nan
    frame.to_csv(path, index=False)
    return frame


def _real_class_stats(ee: Any, env: Any, lulc_asset: str, year: int, grid: dict) -> tuple[list[dict], dict]:
    _, aoi_geometry = shared_contract.load(ROOT)
    eligible = shared_contract.ee_eligible(ee, grid, aoi_geometry).unmask(0, sameFootprint=False)
    region = region_for_grid(grid)
    lulc = ee.Image(lulc_asset).select("class_id")
    lst = env.select("lst_c")
    base_valid = eligible.And(lst.mask().gt(0)).And(lulc.mask().gt(0))
    rows = []
    reducer = (ee.Reducer.count().combine(ee.Reducer.mean(), sharedInputs=True)
               .combine(ee.Reducer.median(), sharedInputs=True)
               .combine(ee.Reducer.stdDev(), sharedInputs=True).unweighted())
    for class_id, label in CLASS_LABELS.items():
        masked = lst.updateMask(base_valid.And(lulc.eq(class_id))).rename("lst_c")
        values = masked.reduceRegion(
            reducer=reducer, geometry=region, crs=grid["crs"],
            crsTransform=grid["transform"], maxPixels=2e9, tileScale=4,
        ).getInfo()
        n = int(values.get("lst_c_count", 0) or 0)
        rows.append({
            "year": year, "class_id": class_id, "class_name": label,
            "n_valid": n, "area_km2": n * 900 / 1_000_000,
            "mean_c": values.get("lst_c_mean"), "median_c": values.get("lst_c_median"),
            "sd_c": values.get("lst_c_stdDev"),
        })
    table = {row["class_id"]: row for row in rows}
    built, veg = table[1], table[2]
    contrast = {
        "year": year, "built_up_mean_c": built["mean_c"], "vegetation_mean_c": veg["mean_c"],
        "built_up_valid_km2": built["area_km2"], "vegetation_valid_km2": veg["area_km2"],
        "built_up_minus_vegetation_c": (
            built["mean_c"] - veg["mean_c"] if built["mean_c"] is not None and veg["mean_c"] is not None else None
        ),
    }
    return rows, contrast


def write_report(out_dir: Path = OUT) -> None:
    validation = json.loads((out_dir / "validation_final.json").read_text(encoding="utf-8"))
    regressions = pd.read_csv(out_dir / "regression.csv")
    classes = pd.read_csv(out_dir / "class_stats.csv")
    contrasts = pd.read_csv(out_dir / "contrast.csv")
    lines = [
        "# Surface temperature and spectral-index analysis", "",
        "## Methods", "",
        "Daytime clear-sky land-surface temperature was converted from kelvin to Celsius once. "
        "NDVI, NDBI and open-water NDWI were calculated from already-scaled Landsat reflectance "
        "with explicit ratios. Exact zero denominators are nodata; negative reflectance and nonzero "
        "negative sums are retained. Each output band keeps its own validity mask.", "",
        "Five annual composites use Landsat Collection 2 Level 2 scenes from January 1 through May 1 "
        "(January–April), with fill, dilated-cloud, cirrus, cloud, shadow, snow and saturation pixels masked. "
        "Exports use EPSG:32643, 30 m, 1100×1120 and transform [30,0,776640,0,-30,1433340].", "",
        "Regression uses the same jointly valid pixels for all four environmental bands. Each 300 m cell "
        "is aligned to 10×10 source pixels; cells are retained when joint validity is at least 50% of "
        "eligible in-AOI pixel centers. Class-temperature summaries use each class's own valid temperature "
        "denominator. The surface heat contrast is mean built-up minus mean vegetation.", "",
        "## Annual coverage and quantiles", "",
        "| Year | Scenes | Band | Valid fraction | Min | P2 | Median | P98 | Max |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for year in validation:
        q = year["quantiles"]
        for band in OUTPUT_BANDS:
            lines.append(
                f"| {year['year']} | {year['source_scene_count']} | {band} | "
                f"{year['valid_fraction_by_band'][band]:.6f} | {q[f'{band}_p0']:.3f} | "
                f"{q[f'{band}_p2']:.3f} | {q[f'{band}_p50']:.3f} | "
                f"{q[f'{band}_p98']:.3f} | {q[f'{band}_p100']:.3f} |"
            )
    lines.extend([
        "", "Observation-count percentiles by year are in results/thermal/validation_final.json; "
        "per-band counts and value summaries are in results/thermal/coverage.csv.", "",
        "## Cell relationships", "",
        "| Year | Cells total | Retained | R² | Intercept | NDVI coef. | NDBI coef. | NDWI coef. | Condition no. | Moran's I |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for row in regressions.to_dict("records"):
        lines.append(
            f"| {int(row['year'])} | {int(row['n_cells_total'])} | {int(row['n_cells'])} | "
            f"{row['r2']:.4f} | {row['intercept']:.3f} | {row['ndvi_coefficient']:.3f} | "
            f"{row['ndbi_coefficient']:.3f} | {row['ndwi_coefficient']:.3f} | "
            f"{row['condition_number']:.3f} | {row['moran_i_residuals']:.3f} |"
        )
    lines.extend([
        "", "Predictor correlations, single-index fallback fits when collinearity is high, residual diagnostics "
        "and exact retained-cell counts are in results/thermal/regression.csv and "
        "results/thermal/correlations.csv. Scatterplots are results/thermal/scatter_YYYY.png; "
        "cross-year cell-mean distributions are results/thermal/comparison_*.png.", "",
        "## LULC class temperatures", "",
        "| Year | Class | n valid | Valid area (km²) | Mean (°C) | Median (°C) | SD (°C) |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ])
    fmt = lambda value: "NA" if pd.isna(value) else f"{value:.3f}"
    for row in classes.to_dict("records"):
        lines.append(
            f"| {int(row['year'])} | {row['class_name']} ({int(row['class_id'])}) | "
            f"{int(row['n_valid'])} | {row['area_km2']:.4f} | {fmt(row['mean_c'])} | "
            f"{fmt(row['median_c'])} | {fmt(row['sd_c'])} |"
        )
    lines.extend([
        "", "## Built-up minus vegetation contrast", "",
        "| Year | Built-up mean (°C) | Vegetation mean (°C) | Built-up valid km² | Vegetation valid km² | Contrast (°C) |",
        "|---:|---:|---:|---:|---:|---:|",
    ])
    for row in contrasts.to_dict("records"):
        lines.append(
            f"| {int(row['year'])} | {fmt(row['built_up_mean_c'])} | {fmt(row['vegetation_mean_c'])} | "
            f"{row['built_up_valid_km2']:.4f} | {row['vegetation_valid_km2']:.4f} | "
            f"{fmt(row['built_up_minus_vegetation_c'])} |"
        )
    lines.extend([
        "", "## Limitations", "",
        "These are clear-sky daytime surface-temperature associations, not air temperature or causal effects. "
        "Cross-year sensors and acquisition counts differ; valid footprints and observation-count summaries "
        "must accompany comparisons. The shared grid has a padded rectangular extent around the AOI. "
        "Residuals are spatially dependent; Moran's I is descriptive rather than an inferential correction. "
        "Class statistics inherit Parth's map error and label uncertainty. Exact-zero denominator masking "
        "does not remove near-zero sums; outliers should be reviewed before interpretation. "
        "No warmest-class claim is made when coverage is absent.", "",
    ])
    (ROOT / "report" / "sections" / "navya.md").write_text("\n".join(lines), encoding="utf-8")


def run_real(years: tuple[int, ...] = YEARS, out_dir: Path = OUT) -> None:
    import ee
    ee.Initialize(project=PROJECT)
    grid = grid_contract()
    cells = _server_cells(ee, grid)
    manifest = pd.read_csv(ROOT / "manifests" / "navya.csv")
    parth = pd.read_csv(ROOT / "manifests" / "parth.csv")
    lulc_rows = parth[(parth["version"] == "aligned_v4") &
                      (parth["status"] == "asset_grid_verified_drive_export_completed")]
    if len(lulc_rows) < len(years) or not set(years).issubset(set(lulc_rows["year"].astype(int))):
        raise RuntimeError("Parth aligned_v4 manifest lacks one or more matching-year class assets")
    for _, record in lulc_rows[lulc_rows["year"].isin(years)].iterrows():
        asset_info = ee.data.getAsset(record["asset_uri"])
        band = next((item for item in asset_info.get("bands", []) if item.get("id") == "class_id"), None)
        if band is None:
            raise RuntimeError(f"Parth asset has no class_id band: {record['asset_uri']}")
        asset_grid = band.get("grid", {})
        affine = asset_grid.get("affineTransform", {})
        if (asset_grid.get("crsCode") != grid["crs"]
                or asset_grid.get("dimensions") != {"width": grid["width"], "height": grid["height"]}
                or affine.get("scaleX") != grid["transform"][0]
                or affine.get("translateX") != grid["transform"][2]
                or affine.get("scaleY") != grid["transform"][4]
                or affine.get("translateY") != grid["transform"][5]):
            raise RuntimeError(f"Parth class asset is not on the shared grid: {record['asset_uri']}")
    out_dir.mkdir(parents=True, exist_ok=True)
    all_cells, regression_rows, correlations, class_rows, contrasts = {}, [], [], [], []
    for year in years:
        navya_row = manifest[(manifest["year"] == year) & (manifest["version"] == "final")]
        if navya_row.empty:
            raise RuntimeError(f"missing final Navya asset manifest row for {year}")
        env = ee.Image(navya_row.iloc[0]["asset_uri"]).select(list(OUTPUT_BANDS))
        frame = _real_cell_stats(ee, env, year, grid, cells, out_dir)
        all_cells[year] = frame
        diagnostics, corr, predictor_corr, residual = fit_relationships(frame)
        joint = frame[frame["retained"]].dropna(subset=[f"{b}_mean" for b in OUTPUT_BANDS])
        diagnostics["moran_i_residuals"] = moran_i_residuals(joint, residual)
        diagnostics["year"] = year
        coefficients = diagnostics.pop("coefficients")
        diagnostics["ndvi_coefficient"] = coefficients["ndvi"]
        diagnostics["ndbi_coefficient"] = coefficients["ndbi"]
        diagnostics["ndwi_coefficient"] = coefficients["ndwi"]
        diagnostics["single_index_fits"] = json.dumps(diagnostics["single_index_fits"], sort_keys=True)
        regression_rows.append(diagnostics)
        corr.insert(0, "year", year)
        correlations.append(corr)
        predictor_corr.to_csv(out_dir / f"predictor_correlations_{year}.csv")
        match = lulc_rows[lulc_rows["year"] == year]
        if match.empty or not isinstance(match.iloc[0]["asset_uri"], str):
            raise RuntimeError(f"missing matching-year Parth aligned_v4 asset for {year}")
        rows, contrast = _real_class_stats(ee, env, match.iloc[0]["asset_uri"], year, grid)
        class_rows.extend(rows)
        contrasts.append(contrast)
    pd.concat(correlations, ignore_index=True).to_csv(out_dir / "correlations.csv", index=False)
    pd.DataFrame(regression_rows).to_csv(out_dir / "regression.csv", index=False)
    pd.DataFrame(class_rows).to_csv(out_dir / "class_stats.csv", index=False)
    pd.DataFrame(contrasts).to_csv(out_dir / "contrast.csv", index=False)
    make_plots(all_cells, out_dir)
    write_report(out_dir)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--real", action="store_true")
    parser.add_argument("--year", type=int, action="append", choices=YEARS)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    args = parser.parse_args()
    if args.fixture == args.real:
        parser.error("choose exactly one of --fixture or --real")
    if args.fixture:
        print(json.dumps(run_fixture(args.out_dir / "fixture"), indent=2))
    else:
        run_real(tuple(args.year) if args.year else YEARS, args.out_dir)


if __name__ == "__main__":
    main()
