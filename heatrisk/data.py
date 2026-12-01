"""Load the 300 m lattice and the thermal v2 per-cell statistics into one table."""
from __future__ import annotations

import csv
import json
import sqlite3
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import YEARS

ROOT = Path(__file__).resolve().parents[1]
CELLS_GPKG = ROOT / "analysis/change/cells.gpkg"
THERMAL = ROOT / "results/thermal/release/navya_thermal_stats_v2_shared_contract_v2_lulc_v8"
CRS = "EPSG:32643"
CELL_M = 300.0
ORIGIN_X, ORIGIN_Y = 776640.0, 1433340.0
VARS = ("lst_c", "ndvi", "ndbi", "ndwi")


def _gpkg_polygon_bounds(blob: bytes) -> tuple[float, float, float, float]:
    """Envelope of a GeoPackage polygon blob (header envelope if present, else WKB scan)."""
    flags = blob[3]
    env = (flags >> 1) & 0b111
    little = flags & 1
    fmt = "<" if little else ">"
    if env == 1:
        minx, maxx, miny, maxy = struct.unpack(fmt + "4d", blob[8:40])
        return minx, miny, maxx, maxy
    header = 8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env]
    wkb = blob[header:]
    bo = "<" if wkb[0] == 1 else ">"
    n_rings = struct.unpack(bo + "I", wkb[5:9])[0]
    off, xs, ys = 9, [], []
    for _ in range(n_rings):
        n = struct.unpack(bo + "I", wkb[off:off + 4])[0]
        off += 4
        pts = np.frombuffer(wkb[off:off + 16 * n], dtype=bo + "f8").reshape(n, 2)
        xs.extend(pts[:, 0]); ys.extend(pts[:, 1])
        off += 16 * n
    return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Cells:
    """Analysis lattice: one entry per eligible 300 m cell, ordered by cell_id."""
    cell_id: np.ndarray
    row: np.ndarray
    col: np.ndarray
    x: np.ndarray            # centroid easting (EPSG:32643)
    y: np.ndarray            # centroid northing
    bounds: np.ndarray       # (n, 4) minx, miny, maxx, maxy of the clipped cell
    eligible_pixels: np.ndarray
    area_km2: np.ndarray

    def __len__(self) -> int:
        return len(self.cell_id)

    def index(self) -> dict[str, int]:
        return {c: i for i, c in enumerate(self.cell_id)}


def load_cells(path: Path = CELLS_GPKG) -> Cells:
    con = sqlite3.connect(path)
    rows = con.execute(
        "select cell_id, cell_row, cell_col, geom, eligible_pixel_count, eligible_area_km2 from cells order by cell_id"
    ).fetchall()
    con.close()
    b = np.array([_gpkg_polygon_bounds(r[3]) for r in rows])
    row = np.array([r[1] for r in rows], int)
    col = np.array([r[2] for r in rows], int)
    # Centroid of the full 300 m lattice cell (not the AOI-clipped polygon) so distances are on a regular grid.
    x = ORIGIN_X + (col + 0.5) * CELL_M
    y = ORIGIN_Y - (row + 0.5) * CELL_M
    return Cells(np.array([r[0] for r in rows]), row, col, x, y, b,
                 np.array([r[4] for r in rows], int), np.array([r[5] for r in rows], float))


def load_thermal(cells: Cells, folder: Path = THERMAL) -> dict[str, np.ndarray]:
    """Return {f'{var}_{year}': array aligned to cells, NaN where not retained} plus retained masks."""
    idx = cells.index()
    out: dict[str, np.ndarray] = {}
    for year in YEARS:
        for v in VARS:
            out[f"{v}_{year}"] = np.full(len(cells), np.nan)
        out[f"retained_{year}"] = np.zeros(len(cells), bool)
        with (folder / f"cell_stats_{year}.csv").open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                i = idx.get(r["cell_id"])
                if i is None or r["retained"] != "True":
                    continue
                out[f"retained_{year}"][i] = True
                for v in VARS:
                    val = r[f"{v}_mean"]
                    if val not in ("", None):
                        out[f"{v}_{year}"][i] = float(val)
    return out


def release_meta(folder: Path = THERMAL) -> dict:
    return json.loads((folder / "release.json").read_text(encoding="utf-8"))
