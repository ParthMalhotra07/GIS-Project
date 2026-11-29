"""Aggregate aligned observations over the existing 300 m cell grid."""

from functools import lru_cache

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from shapely.geometry import mapping, shape

from analysis.change.grid import cells, check_alignment, eligible_pixels, projected_aoi
from analysis.change.lulc_inputs import class_validity


CLASSES = ("built", "veg", "agri_barren", "water")
INDICES = ("ndvi", "ndbi", "ndwi")
BANDS = ("class_id", "lst_c", *INDICES)
UNITS = dict(class_id="class code", lst_c="degC", **dict.fromkeys(INDICES, "unitless"))
SUPPORTS = ("lulc_pair", "lulc_lst_pair", "lulc_triple")


def read_band(path, grid, name):
    """Validate native alignment, encoding and the GDAL validity mask."""
    with rasterio.open(path) as source:
        check_alignment(source, grid)
        if source.descriptions.count(name) != 1:
            raise ValueError(f"{path}: exactly one named band required for {name}")
        band = source.descriptions.index(name) + 1
        dtype, nodata = ("uint8", 0) if name == "class_id" else ("float32", -9999)
        if source.dtypes[band - 1] != dtype or source.nodatavals[band - 1] != nodata:
            raise ValueError(f"{path}: expected {dtype} and nodata {nodata} for {name}")
        if len(source.files) != 1:
            raise ValueError(f"{path}: external raster sidecars are not bound by the source checksum")
        unit = source.units[band - 1] or source.tags(band).get("units")
        if unit and unit != UNITS[name]:
            raise ValueError(f"{path}: incompatible units for {name}: {unit}")
        values = source.read(band)
        mask = source.read_masks(band) > 0
    if name == "class_id":
        return values, class_validity(values, mask, nodata)
    valid = mask & (values != nodata)
    if not np.isfinite(values[valid]).all():
        raise ValueError(f"{path}: nonfinite values under the valid {name} mask")
    if name == "lst_c" and np.any(valid & ((values <= -273.15) | (values >= 150))):
        raise ValueError(f"{path}: LST inconsistent with terrestrial Celsius")
    return values, valid


def spatial_cells(grid, aoi, domain=None):
    """Keep centre-based cell identity and weight eligible pixels by clipped area."""
    if aoi.is_empty or not aoi.is_valid or aoi.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError("Valid polygonal WGS84 AOI required")
    eligible = eligible_pixels(grid, aoi)
    projected = projected_aoi(grid, aoi)
    to_wgs = Transformer.from_crs(grid.crs, 4326, always_xy=True).transform
    for feature in cells(grid, eligible):
        props = feature["properties"]
        r, c = props["source_row_start"], props["source_col_start"]
        rs, cs = props["source_row_stop"], props["source_col_stop"]
        if domain and not (
            domain["row"] <= r < rs <= domain["row"] + domain["height"]
            and domain["col"] <= c < cs <= domain["col"] + domain["width"]
        ):
            continue
        square = shape(feature["geometry"])
        clipped = square.intersection(projected)
        if clipped.area <= 0:
            raise ValueError(f"Nonpositive AOI area for {props['cell_id']}")
        ys, xs = slice(r, rs), slice(c, cs)
        local = eligible[ys, xs]
        weights = 900.0 * local
        if not projected.covers(square):
            rr, cc = np.where(local)
            west, north = grid.affine @ (c + cc, r + rr)
            pixels = shapely.box(west, north - 30, west + 30, north)
            weights[rr, cc] = shapely.area(shapely.intersection(projected, pixels))
        props = {**props, "area_in_aoi_m2": clipped.area,
                 "represented_area_m2": float(weights.sum())}
        yield props, mapping(shapely.transform(clipped, to_wgs, interleaved=False)), (ys, xs), weights


def support(prefix, weights, valid, area):
    if valid is None:
        return dict.fromkeys((f"{prefix}_valid_pixels", f"{prefix}_valid_area_m2", f"{prefix}_valid_frac"))
    selected = valid & (weights > 0)
    numerator = float(weights[selected].sum())
    if numerator > area + max(1e-6, area * 1e-9):
        raise ValueError("Valid support exceeds cell area inside the AOI")
    return {f"{prefix}_valid_pixels": int(selected.sum()),
            f"{prefix}_valid_area_m2": numerator,
            f"{prefix}_valid_frac": min(1.0, numerator / area)}


def fractions(values, weights):
    total = weights.sum()
    if total == 0:
        return dict.fromkeys(f"{name}_frac" for name in CLASSES)
    return {f"{name}_frac": float(weights[values == code].sum() / total)
            for code, name in enumerate(CLASSES, 1)}


def weighted_mean(values, weights):
    selected = weights > 0
    return float(np.average(values[selected], weights=weights[selected])) if selected.any() else None


def annual_row(layers, weights, area):
    row = {}
    for name, band in layers.items():
        prefix = {"class_id": "lulc", "lst_c": "thermal"}.get(name, name)
        values, valid = band if band is not None else (np.zeros(weights.shape), None)
        row.update(support(prefix, weights, valid, area))
        covered = weights * valid if valid is not None else np.zeros_like(weights)
        if name == "class_id":
            row.update(fractions(values, covered))
        else:
            row["lst_mean_c" if name == "lst_c" else f"{name}_mean"] = weighted_mean(values, covered)
        if name in INDICES:
            selected = valid & (weights > 0) if valid is not None else None
            row[f"{name}_min"] = float(values[selected].min()) if selected is not None and selected.any() else None
            row[f"{name}_max"] = float(values[selected].max()) if selected is not None and selected.any() else None
    index_masks = [layers[name][1] for name in INDICES if layers[name] is not None]
    index_valid = np.logical_and.reduce(index_masks) if len(index_masks) == len(INDICES) else None
    row.update(support("index", weights, index_valid, area))
    lulc, thermal = layers["class_id"], layers["lst_c"]
    joint = lulc[1] & thermal[1] if lulc is not None and thermal is not None else None
    joint_weights = weights * joint if joint is not None else np.zeros_like(weights)
    row.update(support("lulc_lst", weights, joint, area))
    row.update({f"lulc_lst_{key}": value for key, value in
                fractions(lulc[0] if lulc is not None else None, joint_weights).items()})
    row["lulc_lst_mean_c"] = weighted_mean(thermal[0], joint_weights) if thermal is not None else None
    missing = [name for name in BANDS if layers[name] is None]
    empty = [name for name in BANDS if layers[name] is not None
             and not np.any(layers[name][1] & (weights > 0))]
    reasons = [label + ":" + ",".join(names) for label, names in
               (("missing_band", missing), ("no_valid_pixels", empty)) if names]
    row["availability_status"] = ("unavailable" if len(missing) + len(empty) == len(BANDS)
                                  else "partial" if reasons else "available")
    row["unavailable_reason"] = ";".join(reasons) or None
    return row


def period_row(observations, weights, area, support_id):
    bands = [obs["class_id"] for obs in observations]
    thermal = [obs["lst_c"] for obs in observations] if support_id == "lulc_lst_pair" else []
    required = bands + thermal
    valid = np.logical_and.reduce([band[1] for band in required]) if all(b is not None for b in required) else None
    covered = weights * valid if valid is not None else np.zeros_like(weights)
    total = covered.sum()
    labels = ("start", "end") if len(bands) == 2 else ("start", "middle", "end")
    row = {"support_id": support_id, **support("joint", weights, valid, area)}
    for label, band in zip(labels, bands):
        values = None if band is None else band[0]
        row.update({f"{label}_{key}": value for key, value in fractions(values, covered).items()})
    start = weighted_mean(thermal[0][0], covered) if thermal and total else None
    end = weighted_mean(thermal[1][0], covered) if thermal and total else None
    row.update(start_lst_c=start, end_lst_c=end,
               delta_lst_c=end - start if start is not None else None)
    for key in ("built_frac", "veg_frac"):
        row[f"delta_{key}"] = row[f"end_{key}"] - row[f"start_{key}"] if total else None
    for key in ("veg_to_built_frac", "veg_persistence_frac", "new_built_frac"):
        row[key] = None
    if total and len(bands) == 2:
        old, new = bands[0][0], bands[1][0]
        row.update(veg_to_built_frac=float(covered[(old == 2) & (new == 1)].sum() / total),
                   veg_persistence_frac=float(covered[(old == 2) & (new == 2)].sum() / total),
                   new_built_frac=float(covered[(old != 1) & (new == 1)].sum() / total))
    row["unavailable_reason"] = ("missing_required_band" if valid is None
                                 else "no_joint_valid_pixels" if not total else None)
    return row


def build_tables(grid, aoi, identity, descriptions, domain=None, hotspots=None):
    if domain:
        grid.window(**domain)
    hotspots = hotspots or {}

    @lru_cache(maxsize=None)
    def load(path, name):
        return read_band(path, grid, name)

    years = sorted(descriptions)
    data = {year: {name: load(descriptions[year][name]["path"], name)
                   if name in descriptions[year] else None for name in BANDS} for year in years}
    geometry, annual, periods = [], [], []
    for props, geom, window, weights in spatial_cells(grid, aoi, domain):
        area = props["area_in_aoi_m2"]
        key = {**identity, "cell_id": props["cell_id"]}
        geometry.append({"type": "Feature", "geometry": geom, "properties": {
            **key, "area_in_aoi_m2": area, "represented_area_m2": props["represented_area_m2"],
            "eligible_pixels": props["eligible_pixel_count"]}})
        clipped = {year: {name: (band[0][window], band[1][window]) if band is not None else None
                          for name, band in data[year].items()} for year in years}
        for year in years:
            hotspot = hotspots.get((props["cell_id"], year), {})
            annual.append({**key, "year": year, "area_in_aoi_m2": area,
                           **annual_row(clipped[year], weights, area),
                           "hotspot_flag": hotspot.get("hot"),
                           "hotspot_z": hotspot.get("z"), "hotspot_p": hotspot.get("p_upper"),
                           "hotspot_status": hotspot.get("inference_status", "unavailable")})
        for index in range(len(years) - 1):
            start, end = years[index:index + 2]
            for basis in SUPPORTS[:2]:
                periods.append({**key, "period_start": start, "period_end": end, "period_middle": None,
                                "area_in_aoi_m2": area,
                                **period_row([clipped[start], clipped[end]], weights, area, basis)})
            if index + 2 < len(years):
                last = years[index + 2]
                periods.append({**key, "period_start": start, "period_end": last, "period_middle": end,
                                "area_in_aoi_m2": area,
                                **period_row([clipped[start], clipped[end], clipped[last]], weights, area,
                                             "lulc_triple")})
    if not geometry:
        raise ValueError("No canonical cells in the requested study domain")
    return geometry, annual, periods
