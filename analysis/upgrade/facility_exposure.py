"""F04 area-weighted satellite surface heat screening around mapped facilities."""

from collections import Counter, defaultdict
from datetime import date
import json
import math
from pathlib import Path

import numpy as np
from pyproj import CRS, Transformer
import shapely
from shapely.geometry import mapping, shape

from analysis.change.grid import fingerprint
from analysis.change.lulc_inputs import YEARS

from .exposure import check_thermal_review, number
from .facility_source import TYPES
from .release import load_release, staged_output, write_csv, write_json

WGS84 = "EPSG:4326"


def validate_config(config):
    radii = config["buffers_m"]
    if (not config["version"] or config["heat_year"] not in YEARS or not radii
            or any(type(r) is not int or r <= 0 for r in radii)
            or sorted(set(radii)) != radii or not 0 < config["minimum_coverage"] <= 1
            or config["ranking_hotspot_basis"] not in {"persistent", "annual"}):
        raise ValueError("Invalid facility exposure configuration")


def load_inventory(path, is_fixture):
    manifest = json.loads(path.read_text())
    if (manifest.get("is_fixture") is not is_fixture or not manifest.get("source_id")
            or not manifest.get("version")):
        raise ValueError("Facility snapshot identity differs from the analysis release")
    date.fromisoformat(manifest["observation_date"])
    if not is_fixture and (not manifest.get("license") or not manifest.get("attribution")):
        raise ValueError("Real facility snapshots need license and attribution")
    dataset = (path.parent / manifest["path"]).resolve()
    if manifest["sha256"] != fingerprint(dataset):
        raise ValueError("Facility inventory checksum mismatch")
    for prefix in ("query", "snapshot"):
        if f"{prefix}_path" in manifest:
            attached = path.parent / manifest[f"{prefix}_path"]
            if manifest[f"{prefix}_sha256"] != fingerprint(attached):
                raise ValueError(f"Facility {prefix} checksum mismatch")
    facilities = json.loads(dataset.read_text())["features"]
    seen, source_ids = set(), set()
    for feature in facilities:
        props = feature["properties"]
        fid = props["facility_id"]
        ids = props["source_ids"]
        geom = shape(feature["geometry"])
        if (not fid or fid in seen or props["facility_type"] not in TYPES or not ids
                or len(set(ids)) != len(ids) or source_ids.intersection(ids)):
            raise ValueError(f"Duplicate or invalid facility identity: {fid}")
        if (geom.is_empty or not geom.is_valid or geom.geom_type not in {"Point", "Polygon", "MultiPolygon"}
                or not all(math.isfinite(value) for value in geom.bounds)):
            raise ValueError(f"Invalid point or polygon geometry for {fid}")
        seen.add(fid)
        source_ids.update(ids)
    return manifest, sorted(facilities, key=lambda f: f["properties"]["facility_id"])


def cell_metrics(annual, year, vegetation_allowed):
    observations, history = {}, defaultdict(dict)
    for row in annual:
        date_year, cid = int(row["year"]), row["cell_id"]
        tested = row["hotspot_status"] == "tested"
        if tested and row["hotspot_flag"] in ("True", "False"):
            history[cid][date_year] = row["hotspot_flag"] == "True"
        if date_year == year:
            observations[cid] = {
                "lst_mean_c": number(row["lst_mean_c"]),
                "thermal_support": number(row["thermal_valid_frac"]),
                "veg_frac": number(row["veg_frac"]) if vegetation_allowed else None,
                "vegetation_support": number(row["lulc_valid_frac"]) if vegetation_allowed else None,
            }
    for cell, metrics in observations.items():
        states = history[cell]
        metrics.update(annual_hotspot=states.get(year), persistent_hotspot=None,
                       hotspot_frequency=None)
        if set(states) == set(YEARS):
            frequency = sum(states.values())
            metrics.update(persistent_hotspot=frequency >= 3, hotspot_frequency=frequency)
    return observations


def area_mean(rows, area, field, coverage=None):
    total, numerator = 0.0, 0.0
    for values, intersection in rows:
        value = values[field]
        if value is None:
            continue
        available = values[coverage] if coverage else 1
        if not available:
            continue
        if not 0 <= available <= 1:
            raise ValueError(f"Invalid cell availability for {field}")
        weight = float(intersection) * available
        total += weight
        numerator += float(value) * weight
    return (numerator / total if total else None, min(1.0, total / area) if area else None, total)


def buffer_statistics(anchor, radius, cells, tree, metrics):
    buffer = anchor.buffer(radius, quad_segs=32)
    indexes = tree.query(buffer, predicate="intersects")
    areas = shapely.area(shapely.intersection(cells[indexes], buffer))
    area = math.fsum(areas)
    if area > buffer.area + max(1e-6, buffer.area * 1e-9):
        raise ValueError("The analysis cells overlap within the facility buffer")
    rows = [(metrics[index], overlap) for index, overlap in zip(indexes, areas) if overlap > 0]
    lst, thermal_coverage, thermal_area = area_mean(rows, area, "lst_mean_c", "thermal_support")
    vegetation, veg_coverage, veg_area = area_mean(rows, area, "veg_frac", "vegetation_support")
    hotspot, hotspot_coverage, _ = area_mean(rows, area, "annual_hotspot")
    persistent, persistence_coverage, _ = area_mean(rows, area, "persistent_hotspot")
    frequency, _, _ = area_mean(rows, area, "hotspot_frequency")
    return {
        "buffer_area_m2": buffer.area, "analysis_area_m2": area,
        "buffer_in_analysis_frac": min(1.0, area / buffer.area),
        "contributing_cells": len(rows), "lst_mean_c": lst, "thermal_valid_frac": thermal_coverage,
        "thermal_valid_area_m2": thermal_area, "vegetation_frac": vegetation,
        "vegetation_valid_frac": veg_coverage, "vegetation_valid_area_m2": veg_area,
        "annual_hotspot_overlap_frac": hotspot, "annual_hotspot_valid_frac": hotspot_coverage,
        "persistent_hotspot_overlap_frac": persistent, "persistence_valid_frac": persistence_coverage,
        "mean_hot_year_count": frequency,
    }


def rank_facilities(rows, config):
    groups = defaultdict(list)
    limit = config["minimum_coverage"]
    basis = config["ranking_hotspot_basis"]
    overlap_field = f"{basis}_hotspot_overlap_frac"
    coverage_field = "persistence_valid_frac" if basis == "persistent" else "annual_hotspot_valid_frac"
    for row in rows:
        reasons = []
        if not row["analysis_area_m2"]:
            reasons.append("no_buffer_in_analysis_footprint")
        elif row["lst_mean_c"] is None:
            reasons.append("no_thermal_support")
        elif row["thermal_valid_frac"] < limit:
            reasons.append("low_thermal_coverage")
        if row[overlap_field] is None:
            reasons.append(f"no_{basis}_hotspot_support")
        elif row[coverage_field] < limit:
            reasons.append(f"low_{basis}_hotspot_coverage")
        row.update(priority_rank=None, ranking_hotspot_basis=basis,
                   rank_status="eligible" if not reasons else "unavailable",
                   unavailable_reason=";".join(reasons) or None)
        if not reasons:
            groups[row["facility_type"], row["buffer_m"]].append(row)
    for cohort in groups.values():
        # Use vegetation only where the entire comparison cohort has coverage.
        use_veg = all((row["vegetation_valid_frac"] or 0) >= limit for row in cohort)
        ordered = sorted(cohort, key=lambda row: (
            -row[overlap_field], -row["lst_mean_c"], row["vegetation_frac"] if use_veg else 0,
            row["facility_id"]))
        for index, row in enumerate(ordered, 1):
            row.update(priority_rank=index, vegetation_in_ranking=use_veg,
                       suggested_follow_up="Check shade and take field temperature measurements")
    return rows


def analyze(facilities, cell_features, metrics, manifest, source, config):
    crs = CRS.from_user_input(manifest["crs"])
    if not crs.is_projected or any(axis.unit_name != "metre" for axis in crs.axis_info):
        raise ValueError("Facility buffers require a projected metre CRS")
    project = Transformer.from_crs(WGS84, crs, always_xy=True).transform
    inverse = Transformer.from_crs(crs, WGS84, always_xy=True).transform
    identities = {key: manifest[key] for key in ("release_id", "grid_id", "is_fixture")}
    cell_shapes = np.array([shapely.transform(shape(feature["geometry"]), project, interleaved=False)
                            for feature in cell_features], dtype=object)
    tree = shapely.STRtree(cell_shapes)
    cell_rows = [metrics[feature["properties"]["cell_id"]] for feature in cell_features]
    rows, features = [], []
    for feature in facilities:
        props = feature["properties"]
        geom = shapely.transform(shape(feature["geometry"]), project, interleaved=False)
        anchor = geom.representative_point()
        anchor_geo = mapping(shapely.transform(anchor, inverse, interleaved=False))
        key = {**identities, "facility_id": props["facility_id"], "name": props["name"],
               "facility_type": props["facility_type"], "source_ids": "|".join(props["source_ids"]),
               "source_version": source["version"], "facility_observation_date": source["observation_date"],
               "facility_source": source["source_id"], "heat_year": config["heat_year"],
               "facility_capacity": None, "geometry_id": props["facility_id"]}
        features.append({"type": "Feature", "geometry": feature["geometry"], "properties": {
            **key, "analysis_anchor_wgs84": anchor_geo,
        }})
        for radius in config["buffers_m"]:
            results = buffer_statistics(anchor, radius, cell_shapes, tree, cell_rows)
            rows.append({**key, "buffer_m": radius, **results,
                         "vegetation_in_ranking": False, "suggested_follow_up": None,
                         "interpretation": "Current mapped facilities overlaid on historical observations"})
    rows = rank_facilities(rows, config)
    primary = {row["facility_id"]: row for row in rows if row["buffer_m"] == config["buffers_m"][0]}
    map_fields = ("buffer_m", "lst_mean_c", "annual_hotspot_overlap_frac", "persistent_hotspot_overlap_frac",
                  "vegetation_frac", "priority_rank", "rank_status", "unavailable_reason")
    for feature in features:
        props = feature["properties"]
        props.update({field: primary[props["facility_id"]][field] for field in map_fields})
    return rows, features


def write_blocked(output, reasons, identity=None):
    with staged_output(output) as stage:
        write_json(stage / "facility_exposure_summary.json", {
            **(identity or {}), "feature": "F04", "validation_status": "blocked",
            "unavailable_reasons": reasons,
        })


def run_facilities(release_path, source_manifest, config_path, output, thermal_review=None):
    config = json.loads(config_path.read_text())
    validate_config(config)
    input_manifest = release_path / "release_manifest.json"
    missing = [reason for path, reason in ((input_manifest, "missing_thermal_release"),
                                           (source_manifest, "missing_facility_inventory")) if not path.is_file()]
    if missing:
        write_blocked(output, missing)
        return
    manifest, cells, annual, _ = load_release(release_path)
    identity = {key: manifest[key] for key in ("release_id", "grid_id", "is_fixture")}
    source, facilities = load_inventory(source_manifest, manifest["is_fixture"])
    if not facilities:
        write_blocked(output, ["empty_facility_inventory"], identity)
        return
    if not any(int(row["year"]) == config["heat_year"] and number(row["thermal_valid_frac"])
               for row in annual):
        write_blocked(output, ["no_thermal_support_for_selected_year"], identity)
        return
    input_sha = fingerprint(input_manifest)
    reviewed = manifest["is_fixture"]
    review_sha = None
    if not manifest["is_fixture"]:
        if thermal_review is None or not thermal_review.is_file():
            write_blocked(output, ["missing_thermal_qa"], identity)
            return
        review = check_thermal_review(thermal_review, input_sha, config["heat_year"])
        review_sha = fingerprint(thermal_review)
        reviewed = review.get("vegetation_validation_status") == "validated" and bool(review.get("vegetation_evidence"))
    metrics = cell_metrics(annual, config["heat_year"], reviewed)
    rows, features = analyze(facilities, cells, metrics, manifest, source, config)
    counts = Counter((r["facility_type"], r["buffer_m"], r["rank_status"]) for r in rows)
    status = "experimental" if manifest["is_fixture"] else "not_evaluated"
    ranking_examples = [{
        key: r[key] for key in ("facility_id", "facility_type", "buffer_m", "priority_rank", "suggested_follow_up")
    } for r in rows if r["priority_rank"] == 1]
    with staged_output(output) as stage:
        write_csv(stage / "facility_exposure.csv", rows, list(rows[0]))
        write_json(stage / "facility_exposure.geojson", {
            "type": "FeatureCollection", "features": features, "attribution": source.get("attribution"),
            "license_url": source.get("license_url"),
        })
        write_json(stage / "facility_exposure_summary.json", {
            **identity, "feature": "F04", "validation_status": status, "configuration": config,
            "unique_facilities": len(features), "buffer_rows": len(rows), "ranking_examples": ranking_examples,
            "counts_by_type_buffer_and_rank_status": [
                {"facility_type": facility_type, "buffer_m": radius, "rank_status": rank_status, "count": n}
                for (facility_type, radius, rank_status), n in sorted(counts.items())
            ],
            "facility_observation_date": source["observation_date"],
            "vegetation_status": "available_where_supported" if reviewed else "awaiting_independent_vegetation_qa",
            "limitations": [
                "Current mapped facilities overlaid on historical observations.",
                "Facility inventory completeness, capacity and site conditions are unknown.",
                "Estimates assume cell-average temperature, vegetation and validity represent each intersecting portion.",
                "Coverage denominators use the intersection of the buffer with the analysis footprint.",
                "Hotspot overlap uses the area of cells with a definitive label as its denominator.",
                "Priority is a screening rank within facility type and buffer, based on hotspot overlap and then LST.",
            ],
        })
        write_json(stage / "facility_exposure_manifest.json", {
            **identity, "feature": "F04", "schema_version": 1, "validation_status": status,
            "configuration_sha256": fingerprint(config_path), "input_manifest_sha256": input_sha,
            "thermal_review_sha256": review_sha, "facility_manifest_sha256": fingerprint(source_manifest),
            "implementation_sha256": fingerprint(Path(__file__)),
            "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())},
        })
