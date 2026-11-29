"""Prepare and audit the native JRC population tile covering the study area."""

import argparse
from datetime import date
import math
from pathlib import Path
from zipfile import ZipFile

from pyproj import Transformer
import rasterio
from rasterio.windows import Window, from_bounds
import shapely

from analysis.change.grid import fingerprint, load_contract

from .exposure import GHSL_ID, MOLLWEIDE, allocate_population
from .features import spatial_cells
from .release import staged_output, write_json

TILE = "R8_C26"
MEMBER = f"{GHSL_ID}_{TILE}.tif"
ARCHIVE_URL = (
    "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_POP_GLOBE_R2023A/"
    "GHS_POP_E2020_GLOBE_R2023A_54009_100/V1-0/tiles/"
    f"{GHSL_ID}_{TILE}.zip"
)


def prepare_population(archive, output, download_date):
    grid, aoi, _ = load_contract()
    transform = Transformer.from_crs(4326, MOLLWEIDE, always_xy=True).transform
    projected = shapely.transform(shapely.segmentize(aoi, 0.001), transform, interleaved=False)
    with ZipFile(archive) as package:
        package.getinfo(MEMBER)

    with staged_output(output) as stage:
        crop = stage / "ghs_pop_2020_native_aoi.tif"
        with rasterio.open(f"zip://{archive.resolve()}!{MEMBER}") as source:
            window = from_bounds(*projected.bounds, transform=source.transform)
            col, row = math.floor(window.col_off) - 1, math.floor(window.row_off) - 1
            right = math.ceil(window.col_off + window.width) + 1
            bottom = math.ceil(window.row_off + window.height) + 1
            if not (0 <= col < right <= source.width and 0 <= row < bottom <= source.height):
                raise ValueError("The JRC tile does not enclose the full AOI crop")
            window = Window(col, row, right - col, bottom - row)
            profile = source.profile.copy()
            profile.update(width=right-col, height=bottom-row, transform=source.window_transform(window))
            with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
                with rasterio.open(crop, "w", **profile) as target:
                    target.write(source.read(1, window=window), 1)
                    target.write_mask(source.read_masks(1, window=window))
                    target.set_band_description(1, "population_count")
                    target.set_band_unit(1, "people_per_pixel")
            verification = {
                "archive_member": MEMBER, "raster_crs": str(source.crs),
                "source_window_col_row_width_height": [col, row, right-col, bottom-row],
                "source_grid_transform": list(source.transform)[:6],
            }
        geometry = [{"type": "Feature", "geometry": geom, "properties": props}
                    for props, geom, _, _ in spatial_cells(grid, aoi)]
        allocation, conservation = allocate_population(crop, geometry, fixture=False)
        write_json(stage / "population_input_qa.json", {
            "validation_status": "validated", "scope": "Population input grid, mask and numerical conservation",
            "grid_id": grid.grid_id, "cell_count": len(geometry), "is_fixture": False, **verification,
            "cells_with_valid_population": sum(row["population_est"] is not None for row in allocation.values()),
            "cells_at_or_above_90_percent": sum(row["population_valid_frac"] >= 0.9 for row in allocation.values()),
            "conservation": conservation,
        })
        write_json(stage / "population_manifest.json", {
            "is_fixture": False, "source_id": GHSL_ID, "version": "R2023A V1.0", "tile": TILE,
            "observation_year": 2020, "download_date": download_date.isoformat(),
            "units": "people_per_pixel", "attribution": "European Commission, Joint Research Centre (JRC), GHS-POP R2023A",
            "archive_url": ARCHIVE_URL, "archive_sha256": fingerprint(archive),
            "path": crop.name, "sha256": fingerprint(crop),
            "input_qa_sha256": fingerprint(stage / "population_input_qa.json"),
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--download-date", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    prepare_population(args.archive, args.output, args.download_date)


if __name__ == "__main__":
    main()
