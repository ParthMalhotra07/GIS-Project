"""F02 residential population and satellite surface heat screening."""

import json
import math
from pathlib import Path

import numpy as np
from pyproj import CRS, Transformer
import rasterio
from rasterio.windows import Window, from_bounds
import shapely
from shapely.geometry import shape

from analysis.change.grid import fingerprint
from analysis.change.lulc_inputs import YEARS

from .release import load_release, staged_output, write_csv, write_json

MOLLWEIDE = CRS.from_user_input("ESRI:54009")
GHSL_ID = "GHS_POP_E2020_GLOBE_R2023A_54009_100_V1_0"


def allocate_population(path, features, *, fixture):
    """Allocate valid native counts by area overlap, conserving the footprint total."""
    with rasterio.open(path) as src:
        crs = CRS.from_user_input(src.crs)
        if crs != MOLLWEIDE:
            raise ValueError("Expected the native World Mollweide equal-area population grid")
        affine = src.transform
        if (src.count != 1 or affine.b != 0 or affine.d != 0 or affine.a <= 0
                or affine.e >= 0 or src.nodata is None or len(src.files) != 1):
            raise ValueError("Expected one north-up count band with internal nodata/mask")
        if not fixture and (affine.a != 100 or affine.e != -100 or src.nodata != -200):
            raise ValueError("Expected GHS-POP R2023A 100 m native pixels and nodata -200")
        units = src.units[0] or src.tags(1).get("units")
        if units and units not in {"people", "persons", "people/pixel", "people_per_pixel"}:
            raise ValueError(f"Unrecognised population count units: {units}")
        project = Transformer.from_crs(4326, crs, always_xy=True).transform
        cells = np.array([
            shapely.transform(shapely.segmentize(shape(f["geometry"]), 0.00025),
                              project, interleaved=False) for f in features
        ], dtype=object)
        area = shapely.area(cells)
        if np.any(~np.isfinite(area) | (area <= 0)) or not np.all(shapely.is_valid(cells)):
            raise ValueError("Invalid cells in the population source CRS")
        footprint = shapely.union_all(cells)
        if not math.isclose(float(area.sum()), footprint.area, rel_tol=1e-9, abs_tol=1e-5):
            raise ValueError("Analysis cells overlap in the population CRS")
        shapely.prepare(footprint)
        counts = np.zeros(len(cells))
        covered = np.zeros(len(cells))
        independent_totals = []
        pixel_area = -affine.a * affine.e
        raw = from_bounds(*footprint.bounds, transform=affine)
        row_start, col_start = max(0, math.floor(raw.row_off)), max(0, math.floor(raw.col_off))
        row_stop = min(src.height, math.ceil(raw.row_off + raw.height))
        col_stop = min(src.width, math.ceil(raw.col_off + raw.width))
        tree = shapely.STRtree(cells)
        if col_start < col_stop:
            for row in range(row_start, row_stop, 256):
                window = Window(col_start, row, col_stop - col_start, min(256, row_stop - row))
                band = src.read(1, window=window, masked=True)
                valid_r, valid_c = np.where(~np.ma.getmaskarray(band))
                values = band.data[valid_r, valid_c].astype("float64")
                west, north = affine @ (valid_c + col_start, valid_r + row)
                pixels = shapely.box(west, north + affine.e, west + affine.a, north)
                # An independent integral clips native pixels directly to the union,
                # while allocation below sums individual cell intersections.
                inside = shapely.contains_properly(footprint, pixels)
                boundary = ~inside & shapely.intersects(footprint, pixels)
                overlap = np.where(inside, pixel_area, 0.0)
                overlap[boundary] = shapely.area(shapely.intersection(pixels[boundary], footprint))
                in_aoi = overlap > 0
                if np.any(~np.isfinite(values[in_aoi]) | (values[in_aoi] < 0)):
                    raise ValueError("Invalid unmasked population counts inside the study footprint")
                independent_totals.append(float(np.dot(values[in_aoi], overlap[in_aoi]) / pixel_area))
                pixels, values = pixels[in_aoi], values[in_aoi]
                ps, cs = tree.query(pixels, predicate="intersects")
                intersections = shapely.area(shapely.intersection(pixels[ps], cells[cs]))
                np.add.at(covered, cs, intersections)
                np.add.at(counts, cs, intersections * values[ps] / pixel_area)
        independent = math.fsum(independent_totals)
        # Exclude sub-square-millimetre projection noise at touching boundaries.
        negligible = covered <= 1e-6
        covered[negligible] = 0
        counts[negligible] = 0
        allocated = math.fsum(counts)
        if not math.isclose(independent, allocated, rel_tol=1e-9, abs_tol=1e-6):
            raise ValueError("Allocated counts fail conservation against the direct footprint total")
        if np.any(covered > area + np.maximum(area * 1e-9, 1e-5)):
            raise ValueError("Population support exceeds analysis area")
    result = {feature["properties"]["cell_id"]: {
        "population_est": float(count) if support > 0 else None,
        "population_covered_area_m2": float(support),
        "population_denominator_area_m2": float(denominator),
        "population_valid_frac": min(1.0, float(support / denominator)),
    } for feature, count, support, denominator in zip(features, counts, covered, area)}
    return result, {"direct_footprint_population": independent, "allocated_population": allocated,
                    "residual_people": allocated - independent, "relative_tolerance": 1e-9,
                    "absolute_tolerance_people": 1e-6,
                    "valid_population_area_m2": float(covered.sum()),
                    "footprint_area_m2": float(footprint.area)}


def number(value):
    if value in (None, ""):
        return None
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Nonfinite annual input")
    return result


def rank(rows, minimum, top_k):
    ranked = []
    for record in rows:
        row = dict(record)
        reasons = []
        if row["lst_mean_c"] is None or not row["thermal_valid_frac"]:
            reasons.append("no_thermal_data")
        elif row["thermal_valid_frac"] < minimum:
            reasons.append("low_thermal_coverage")
        if row["population_est"] is None:
            reasons.append("no_population_data")
        elif row["population_valid_frac"] < minimum:
            reasons.append("low_population_coverage")
        row.update(eligible=not reasons, unavailable_reason=";".join(reasons) or None,
                   reference_lst_c=None, heat_excess_c=None, exposure_proxy_person_c=None,
                   heat_rank=None, population_rank=None, exposure_rank=None, heat_to_exposure_rank_gain=None)
        ranked.append(row)
    eligible = [row for row in ranked if row["eligible"]]
    reference = None
    if eligible:
        ordered = sorted(eligible, key=lambda r: (r["lst_mean_c"], r["cell_id"]))
        midpoint = math.fsum(r["area_in_aoi_m2"] for r in ordered) / 2
        cumulative = np.cumsum([r["area_in_aoi_m2"] for r in ordered])
        reference = ordered[int(np.searchsorted(cumulative, midpoint))]["lst_mean_c"]
    for row in eligible:
        excess = max(0.0, row["lst_mean_c"] - reference)
        row.update(reference_lst_c=reference, heat_excess_c=excess,
                   exposure_proxy_person_c=row["population_est"] * excess)
    rankings = {}
    for name, metric in (("heat", "lst_mean_c"), ("population", "population_est"),
                         ("exposure", "exposure_proxy_person_c")):
        ordered = sorted(eligible, key=lambda r: (-r[metric], r["cell_id"]))
        rankings[name] = [row["cell_id"] for row in ordered]
        for i, row in enumerate(ordered, 1):
            row[name + "_rank"] = i
    for row in eligible:
        row["heat_to_exposure_rank_gain"] = row["heat_rank"] - row["exposure_rank"]
    excluded = [row for row in ranked if not row["eligible"]]
    shifts = sorted(eligible, key=lambda r: (-abs(r["heat_to_exposure_rank_gain"]), r["cell_id"]))
    overlap = [{"k_requested": k, "k_used": min(k, len(eligible)),
                **{f"{name}_overlap_with_exposure": len(set(ids[:k]) & set(rankings["exposure"][:k]))
                   for name, ids in rankings.items() if name != "exposure"}} for k in top_k]
    return ranked, {
        "minimum_coverage": minimum, "eligible_cells": len(eligible), "excluded_cells": len(excluded),
        "reference_lst_c": reference, "top_k_overlap": overlap,
        "largest_rank_shifts": [{key: row[key] for key in
                                 ("cell_id", "lst_mean_c", "population_est", "heat_rank",
                                  "exposure_rank", "heat_to_exposure_rank_gain")}
                                for row in shifts[:3] if row["heat_to_exposure_rank_gain"]],
        "eligible_population": math.fsum(row["population_est"] for row in eligible) if eligible else None,
        "excluded_known_population": sum_known(row["population_est"] for row in excluded),
        "excluded_cells_without_population": sum(row["population_est"] is None for row in excluded),
        "excluded_area_m2": math.fsum(row["area_in_aoi_m2"] for row in excluded),
    }


def sum_known(values):
    observed = [value for value in values if value is not None]
    return math.fsum(observed) if observed else None


def hotspot_residents(rows, key):
    known = [row for row in rows if row["eligible"] and row[key] is not None]
    hot = [row for row in known if row[key]]
    return {"estimated_residents": math.fsum(row["population_est"] for row in hot) if known else None,
            "cells_in_footprint": len(hot) if known else None, "eligible_with_hotspot_status": len(known)}


def write_comparison_map(path, features, rows, manifest):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import PatchCollection
    from matplotlib.colors import Normalize
    from matplotlib.figure import Figure
    from matplotlib.path import Path as PlotPath
    from matplotlib.patches import PathPatch

    project = Transformer.from_crs(4326, manifest["crs"], always_xy=True).transform
    patches, ids = [], []
    for feature in features:
        geometry = shapely.orient_polygons(shapely.transform(
            shape(feature["geometry"]), project, interleaved=False))
        for part in shapely.get_parts(geometry):
            rings = [PlotPath(np.asarray(ring.coords), closed=True)
                     for ring in (part.exterior, *part.interiors)]
            patches.append(PathPatch(PlotPath.make_compound_path(*rings)))
            ids.append(feature["properties"]["cell_id"])
    fig = Figure(figsize=(10, 5), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(ncols=2)
    by_id = {row["cell_id"]: row for row in rows}
    eligible_count = sum(row["eligible"] for row in rows)
    for ax, field, title in zip(axes, ("heat_rank", "exposure_rank"),
                                ("Surface heat", "Population-weighted surface heat")):
        ranks = np.ma.masked_invalid([by_id[cell][field] or np.nan for cell in ids])
        ax.set_aspect("equal")
        ax.set_title(title)
        ax.set_axis_off()
        norm = Normalize(vmin=1, vmax=max(2, eligible_count))
        layer = PatchCollection(patches, cmap="magma_r", edgecolors="none", norm=norm)
        layer.cmap = layer.cmap.with_extremes(bad="#c7c9ce")
        layer.set_array(ranks)
        ax.add_collection(layer)
        ax.autoscale_view()
    if eligible_count:
        fig.colorbar(layer, ax=list(axes), label="Rank (1 = highest)", shrink=0.74)
    caption = "Synthetic fixture · " if manifest["is_fixture"] else ""
    fig.suptitle(caption + "2020 · Grey cells have insufficient coverage")
    fig.savefig(path, dpi=150)


def validate_config(config):
    if (config["heat_year"], config["population_year"]) != (2020, 2020):
        raise ValueError("F02 currently accepts the 2020-on-2020 comparison")
    primary, sensitivity = config["minimum_coverage"], config["sensitivity_coverage"]
    top_k = config["top_k"]
    if (not all(type(x) in (float, int) for x in (primary, sensitivity))
            or not 0 < primary < sensitivity <= 1
            or not top_k or any(type(k) is not int or k < 1 for k in top_k)
            or top_k != sorted(set(top_k)) or not config["version"]):
        raise ValueError("Invalid F02 configuration")


def blocked(output, config_path, reasons, identity=None, release_sha=None):
    with staged_output(output) as stage:
        write_json(stage / "exposure_summary.json", {
            **(identity or {}), "feature": "F02", "validation_status": "blocked",
            "unavailable_reasons": reasons, "configuration_sha256": fingerprint(config_path),
            "input_manifest_sha256": release_sha,
        })


def check_thermal_review(path, release_sha, year):
    review = json.loads(path.read_text())
    if (review.get("input_manifest_sha256") != release_sha or review.get("year") != year
            or review.get("validation_status") != "validated" or not review.get("reviewer")
            or not review.get("evidence")):
        raise ValueError(f"Thermal review must attest this exact release and {year} thermal evidence")
    return review


def run_exposure(release_path, config_path, population_manifest, output, thermal_review=None):
    config = json.loads(config_path.read_text())
    validate_config(config)
    manifest_path = release_path / "release_manifest.json"
    reasons = [reason for path, reason in (
        (manifest_path, "missing_thermal_release"), (population_manifest, "missing_population_manifest")
    ) if not path.is_file()]
    if reasons:
        blocked(output, config_path, reasons)
        return
    manifest, features, annual, _ = load_release(release_path)
    release_sha = fingerprint(manifest_path)
    identity = {key: manifest[key] for key in ("release_id", "grid_id", "is_fixture")}
    fixture = identity["is_fixture"]
    population = json.loads(population_manifest.read_text())
    if (population.get("is_fixture") is not fixture or population.get("observation_year") != 2020
            or population.get("units") != "people_per_pixel" or not population.get("version")
            or not population.get("source_id")):
        raise ValueError("Invalid population epoch, source provenance or fixture identity")
    if not fixture and (population["source_id"] != GHSL_ID or not population.get("download_date")
                        or not population.get("attribution")):
        raise ValueError("Expected the documented native 2020 JRC GHS-POP product and attribution")
    raster = (population_manifest.parent / population["path"]).resolve()
    if not raster.is_file():
        reasons.append("missing_population_raster")
    annual_2020 = [r for r in annual if r["year"] == "2020"]
    if not any(number(row["thermal_valid_frac"]) for row in annual_2020):
        reasons.append("no_2020_thermal_support")
    review_digest = None
    if not fixture:
        if thermal_review is None or not thermal_review.is_file():
            reasons.append("missing_2020_thermal_qa")
        else:
            check_thermal_review(thermal_review, release_sha, 2020)
            review_digest = fingerprint(thermal_review)
    if reasons:
        blocked(output, config_path, reasons, identity, release_sha)
        return
    if population.get("sha256") != fingerprint(raster):
        raise ValueError("Population raster checksum mismatch")

    allocation, conservation = allocate_population(raster, features, fixture=fixture)
    by_cell = {}
    for row in annual:
        flag = {"": None, "False": False, "True": True}[row["hotspot_flag"]]
        if flag is not None and row["hotspot_status"] == "tested":
            by_cell.setdefault(row["cell_id"], {})[int(row["year"])] = flag
    rows = []
    for row in sorted(annual_2020, key=lambda r: r["cell_id"]):
        cell = row["cell_id"]
        history = by_cell.get(cell, {})
        persistent = sum(history.values()) >= 3 if set(history) == set(YEARS) else None
        rows.append({**identity, "cell_id": cell, "heat_year": 2020, "population_year": 2020,
                     **allocation[cell], "area_in_aoi_m2": number(row["area_in_aoi_m2"]),
                     "lst_mean_c": number(row["lst_mean_c"]), "thermal_valid_frac": number(row["thermal_valid_frac"]),
                     "hotspot_2020": history.get(2020), "persistent_hotspot": persistent})
    primary, summary = rank(rows, config["minimum_coverage"], config["top_k"])
    sensitivity, alternative = rank(rows, config["sensitivity_coverage"], config["top_k"])
    summary.update(annual_hotspot=hotspot_residents(primary, "hotspot_2020"),
                   persistent_hotspot=hotspot_residents(primary, "persistent_hotspot"))
    alternative.update(annual_hotspot=hotspot_residents(sensitivity, "hotspot_2020"),
                       persistent_hotspot=hotspot_residents(sensitivity, "persistent_hotspot"))
    by_id = {row["cell_id"]: row for row in primary}
    status = "experimental" if fixture else "not_evaluated"
    with staged_output(output) as stage:
        write_csv(stage / "population_exposure.csv", primary, list(primary[0]))
        write_csv(stage / "population_exposure_sensitivity.csv", sensitivity, list(sensitivity[0]))
        write_json(stage / "population_exposure.geojson", {"type": "FeatureCollection", "features": [
            {**feature, "properties": by_id[feature["properties"]["cell_id"]]} for feature in features
        ]})
        write_comparison_map(stage / "exposure_rank_comparison.png", features, primary, manifest)
        write_json(stage / "exposure_summary.json", {
            **identity, "feature": "F02", "validation_status": status, "configuration": config,
            "reference_method": "Lower in-AOI-area-weighted median over eligible cells",
            "ties": "Cell ID ascending", "exposure_units": "person·°C", "conservation": conservation,
            "primary": summary, "sensitivity": alternative,
            "persistent_hotspot_interpretation": "2020 residents estimated within a footprint defined across five observation years",
            "limitations": [
                "Modelled residential counts are allocated uniformly within each valid native source pixel.",
                "Conservation applies to the union of cells in the selected analysis release.",
                "Temperature is daytime satellite land surface temperature. The proxy supports relative screening.",
                "Cell-wide population and heat summaries may represent different subcell support.",
            ],
        })
        write_json(stage / "exposure_manifest.json", {
            **identity, "feature": "F02", "schema_version": 1, "validation_status": status,
            "configuration_sha256": fingerprint(config_path), "input_manifest_sha256": release_sha,
            "thermal_review_sha256": review_digest, "population_manifest_sha256": fingerprint(population_manifest),
            "population_source": population, "implementation_sha256": fingerprint(Path(__file__)),
            "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())},
        })
