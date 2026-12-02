"""Who and what sits inside persistent and emerging heat hotspots.

Facilities come from OpenStreetMap (© OpenStreetMap contributors, ODbL), fetched with
Overpass for the corridor bounding box: schools/colleges/kindergartens, hospitals/clinics/
doctors and bus stops. OSM completeness varies by area, so counts are lower bounds.

Population uses native GHS-POP 2020 counts allocated by area overlap to the study grid.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from pyproj import Transformer

from .data import CELL_M, ORIGIN_X, ORIGIN_Y, Cells

GROUPS = ("school", "health", "bus_stop")


def native_population(cells: Cells, manifest_path: Path) -> tuple[np.ndarray, dict]:
    from analysis.change.grid import fingerprint, load_contract
    from analysis.upgrade.exposure import GHSL_ID, allocate_population
    from analysis.upgrade.features import spatial_cells

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (manifest.get("is_fixture") is not False or manifest.get("source_id") != GHSL_ID
            or manifest.get("observation_year") != 2020 or manifest.get("units") != "people_per_pixel"
            or not manifest.get("attribution")):
        raise ValueError("Expected a real native JRC GHS-POP 2020 population manifest")
    raster = manifest_path.parent / manifest["path"]
    if fingerprint(raster) != manifest.get("sha256"):
        raise ValueError("Population raster checksum mismatch")
    grid, aoi, _ = load_contract()
    features = [{"type": "Feature", "properties": props, "geometry": geom}
                for props, geom, _, _ in spatial_cells(grid, aoi)]
    allocation, conservation = allocate_population(raster, features, fixture=False)
    if allocation.keys() != cells.index().keys():
        raise ValueError("Population allocation and heat-risk lattice have different cells")
    minimum_coverage = min(row["population_valid_frac"] for row in allocation.values())
    if minimum_coverage < 0.90:
        raise ValueError("Population coverage below 90% in one or more cells")
    counts = np.array([allocation[cid]["population_est"] for cid in cells.cell_id], dtype=float)
    return counts, {**manifest, "manifest_sha256": fingerprint(manifest_path),
                    "minimum_cell_population_coverage": minimum_coverage, **conservation}


def facility_counts(cells: Cells, path: Path) -> dict[str, np.ndarray]:
    t = Transformer.from_crs(4326, 32643, always_xy=True)
    lookup = {(r, c): i for i, (r, c) in enumerate(zip(cells.row, cells.col, strict=True))}
    out = {g: np.zeros(len(cells), int) for g in GROUPS}
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["group"] not in out:
                continue
            x, y = t.transform(float(r["lon"]), float(r["lat"]))
            key = (int((ORIGIN_Y - y) // CELL_M), int((x - ORIGIN_X) // CELL_M))
            i = lookup.get(key)
            if i is not None:
                out[r["group"]][i] += 1
    return out


def load_population(cells: Cells, path: Path | None) -> np.ndarray | None:
    if path is None or not path.exists():
        return None
    idx = cells.index()
    pop = np.full(len(cells), np.nan)
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["cell_id"] in idx and r.get("population_2020") not in ("", None):
                pop[idx[r["cell_id"]]] = float(r["population_2020"])
    if np.isnan(pop).all():
        return None
    if not np.all(np.isfinite(pop) & (pop >= 0)):
        raise ValueError("Population CSV must supply finite nonnegative counts for all analysis cells")
    return pop


def run(cells: Cells, hs: dict, fac: dict[str, np.ndarray], pop: np.ndarray | None) -> dict:
    zones = {"persistent_hotspot": hs["persistent"], "emerging_2025_hotspot": hs["emerging"],
             "hot_2025": hs["annual"][2025]["hot"]}
    out = {"source": __doc__.strip().splitlines()[2:5], "zones": {}}
    population_total = float(pop.sum()) if pop is not None else None
    for name, m in zones.items():
        rec = {"cells": int(m.sum()), "area_km2": float(cells.area_km2[m].sum())}
        for g, v in fac.items():
            rec[f"{g}_count"] = int(v[m].sum())
            rec[f"{g}_share_of_corridor"] = float(v[m].sum() / max(v.sum(), 1))
        if pop is not None:
            rec["population_2020"] = float(pop[m].sum())
            rec["population_share"] = rec["population_2020"] / population_total if population_total else None
        out["zones"][name] = rec
    out["corridor_totals"] = {g: int(v.sum()) for g, v in fac.items()}
    if population_total is not None:
        out["corridor_totals"]["population_2020"] = population_total
        out["annual_hotspot_population_2020"] = {
            str(year): float(pop[annual["hot"]].sum()) for year, annual in hs["annual"].items()
        }
    out["population"] = "ghs_pop_2020_per_cell" if pop is not None else "not_run_needs_population_input"
    return out
