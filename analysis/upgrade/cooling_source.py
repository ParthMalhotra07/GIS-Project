"""Prepare exploratory 2020 tree-cover sites and permanent-water exclusions."""

import argparse
from datetime import date
import math
from pathlib import Path

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.features import shapes
from rasterio.windows import Window, from_bounds
from scipy.ndimage import label
import shapely
from shapely.geometry import box, mapping, shape

from analysis.change.grid import fingerprint, load_contract

from .cooling import EXCLUSION_TYPE
from .release import staged_output, write_json

TILE = "N12E075"
SOURCE_URL = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v100/2020/map/"
    f"ESA_WorldCover_10m_2020_v100_{TILE}_Map.tif"
)


def connected_regions(values, valid, code, affine, aoi, project, minimum_area_m2, *, anchors_in_study):
    binary = valid & (values == code)
    labels, total = label(binary)
    # Filter by a generous upper bound on each native pixel's projected area,
    # then apply the exact projected area criterion to every retained outline.
    max_pixel_area = (112_000 * abs(affine.a)) * (112_000 * abs(affine.e))
    status = np.bincount(labels.ravel()) * max_pixel_area >= minimum_area_m2
    status[0] = False
    if anchors_in_study:
        edge_ids = np.unique(np.r_[labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]])
        status[edge_ids] = False
    features = []
    for raw, label_id in shapes(labels.astype("int32", copy=False), mask=status[labels], transform=affine):
        geometry = shapely.make_valid(shape(raw))
        geometry = shapely.union_all([g for g in shapely.get_parts(geometry)
                                     if g.geom_type in ("Polygon", "MultiPolygon")])
        if geometry.is_empty:
            continue
        if anchors_in_study and not aoi.covers(geometry.representative_point()):
            continue
        if not anchors_in_study and not geometry.intersects(aoi):
            continue
        projected = shapely.transform(geometry, project, interleaved=False)
        if projected.area < minimum_area_m2:
            continue
        kind = "vegetation" if anchors_in_study else EXCLUSION_TYPE
        features.append({"type": "Feature", "geometry": mapping(geometry), "properties": {
            "site_id": f"worldcover-2020-{code}-{int(label_id):06d}", "site_type": kind,
            "source_feature_id": f"{TILE}:class-{code}:connected-component-{int(label_id)}",
            "observation_year": 2020, "observation_date": None,
            "source_area_m2": projected.area,
        }})
    return features, total


def prepare_sites(source, output, download_date):
    grid, aoi, _ = load_contract()
    project = Transformer.from_crs(4326, grid.crs, always_xy=True).transform
    with rasterio.open(source) as dataset:
        tags = dataset.tags()
        affine = dataset.transform
        if (dataset.crs.to_epsg() != 4326 or dataset.count != 1 or dataset.dtypes != ("uint8",)
                or dataset.nodata != 0 or tags.get("product_tile") != TILE
                or tags.get("product_version") != "V1.0.0"
                or not tags.get("time_start", "").startswith("2020-01-01")
                or not tags.get("time_end", "").startswith("2020-12-31")
                or not math.isclose(affine.a, 1/12000, rel_tol=1e-6)
                or not math.isclose(affine.e, -1/12000, rel_tol=1e-6)):
            raise ValueError("Expected native ESA WorldCover 2020 v100 tile N12E075")
        crop_footprint = box(*aoi.bounds).buffer(.02).envelope
        if not box(*dataset.bounds).covers(crop_footprint):
            raise ValueError("The native tile does not cover the padded study area")
        window = from_bounds(*crop_footprint.bounds, transform=affine)
        c0, r0 = math.floor(window.col_off), math.floor(window.row_off)
        c1, r1 = math.ceil(window.col_off + window.width), math.ceil(window.row_off + window.height)
        window = Window(c0, r0, c1-c0, r1-r0)
        values = dataset.read(1, window=window, masked=True)
        valid = ~np.ma.getmaskarray(values)
        native_transform = dataset.window_transform(window)
        trees, tree_count = connected_regions(values.data, valid, 10, native_transform,
                                               aoi, project, 10000, anchors_in_study=True)
        masks, water_count = connected_regions(values.data, valid, 80, native_transform,
                                               aoi, project, 0, anchors_in_study=False)
    if not trees:
        raise ValueError("No WorldCover tree-cover candidate sites meet the source threshold")
    with staged_output(output) as stage:
        layer = stage / "sites.geojson"
        write_json(layer, {"type": "FeatureCollection", "features": trees + masks,
                           "attribution": tags["copyright"]})
        write_json(stage / "site_source_qa.json", {
            "source_extent": list(crop_footprint.bounds), "observation_year": 2020, "is_fixture": False,
            "native_window_col_row_width_height": [c0, r0, c1-c0, r1-r0],
            "unmasked_source_fraction": float(valid.mean()), "tree_cover_components_before_screening": tree_count,
            "permanent_water_components_before_screening": water_count, "tree_cover_site_candidates": len(trees),
            "permanent_water_exclusion_geometries": len(masks), "independently_confirmed_lake_sites": 0,
        })
        write_json(stage / "site_manifest.json", {
            "is_fixture": False, "source_id": "ESA WorldCover 2020 v100", "version": "v100-tree-outline-v1",
            "observation_year": 2020, "observation_window": [tags["time_start"], tags["time_end"]],
            "download_date": download_date.isoformat(), "tile": TILE, "source_url": SOURCE_URL,
            "source_sha256": fingerprint(source), "path": layer.name, "sha256": fingerprint(layer),
            "source_qa_sha256": fingerprint(stage / "site_source_qa.json"),
            "attribution": tags["copyright"], "license": tags["license"],
            "validation_status": "candidate_polygons_unreviewed",
            "method": "4-connected native class-10 components >=10000 m2; class-80 outlines used only as exclusions",
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--download-date", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    prepare_sites(args.source, args.output, args.download_date)


if __name__ == "__main__":
    main()
