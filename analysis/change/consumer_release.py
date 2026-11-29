"""Validate a manifest-bound release using portable NumPy or Earth Engine arrays."""
from collections import Counter
import csv
from datetime import date
import io
import json
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from .grid import fingerprint
from .validity import YEARS, class_validity

SCHEMA = {
    "stack": (("blue", "green", "red", "nir", "swir1", "swir2", "lst_k"),
              ("reflectance",)*6 + ("K",), np.dtype("float32"), -9999),
    "qa": (("n_opt", "n_temp"), ("count", "count"), np.dtype("uint16"), None),
    "lulc": (("class_id",), ("class_code",), np.dtype("uint8"), 0),
    "env": (("lst_c", "ndvi", "ndbi", "ndwi"), ("degC", "1", "1", "1"), np.dtype("float32"), -9999),
}
PRIMARY = {2005: ("LT05",), 2010: ("LT05",), 2015: ("LC08",), 2020: ("LC08",), 2025: ("LC08", "LC09")}
VARIANTS = {(year, "primary"): sensors for year, sensors in PRIMARY.items()} | {
    (2025, "l8_only"): ("LC08",), (2025, "l9_only"): ("LC09",)}
QA = {"fill", "dilated_cloud", "cloud", "shadow", "snow", "saturation_used_bands"}
V7_ROOT = "projects/gis-landcover-bengaluru-515517/assets/final/lulc_v7"


def product_schema(product, declared_bands=None):
    names, units, dtype, nodata = SCHEMA[product]
    if product == "qa" and declared_bands == [*names, "eligible"]:
        return (*names, "eligible"), (*units, "boolean"), dtype, nodata
    return names, units, dtype, nodata


def key_for(product):
    return product["year"], product["variant"], product["product"]


def manifest_product(path, row):
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as stream:
            products = list(csv.DictReader(stream))
    else:
        contents = json.loads(path.read_text(encoding="utf-8"))
        products = contents["products"] if isinstance(contents, dict) else contents
    return [p for p in products
            if (str(p.get("year")), p.get("product"), p.get("version"),
                p.get("asset_id", p.get("asset_uri")), p.get("grid_id"), p.get("variant", "primary"))
            == (str(row["year"]), row["product"], row["version"], row["asset_id"], row["grid_id"], row["variant"])]


def inspect_manifest(path, grid, *, allow_fixture=False, required=None):
    """Validate all release identity and lineage claims before loading any arrays."""
    release = json.loads(path.read_text(encoding="utf-8"))
    fixture = release.get("is_fixture")
    rid = release.get("release_id", "")
    if (release.get("schema_version") != 1 or type(fixture) is not bool or not rid
            or fixture != rid.startswith("fixture-") or (fixture and not allow_fixture)):
        raise ValueError("Invalid release identity or fixture mode")
    variants = VARIANTS if required is None else required
    if required is not None and not fixture:
        raise ValueError("Reduced scopes are fixture-only")
    identity = {"release_id": rid, "grid_id": grid.source_grid_id, "aoi_version": grid.aoi_version,
                "crs": grid.crs, "dimensions": [grid.width, grid.height], "affine": list(grid.affine)[:6]}
    if any(release.get(k) != v for k, v in identity.items()):
        raise ValueError("Release grid, dimensions, affine or AOI mismatch")
    records, inventory = {}, {}
    for row in release["products"]:
        key = key_for(row)
        year, variant, product = key
        if key in records or (year, variant) not in variants or product not in SCHEMA:
            raise ValueError(f"Duplicate or unexpected release product {key}")
        if any(row.get(k) != v for k, v in identity.items()) or not all(
            row.get(k) for k in ("version", "producer_manifest_sha256", "asset_id")
        ):
            raise ValueError(f"{key}: product identity, grid or producer provenance mismatch")
        original = (path.parent / row["producer_manifest"]).resolve()
        if not original.is_file() or fingerprint(original) != row["producer_manifest_sha256"]:
            raise ValueError(f"{key}: producer manifest checksum mismatch")
        if len(manifest_product(original, row)) != 1:
            raise ValueError(f"{key}: product is not uniquely present in its producer manifest")
        names, units, dtype, nodata = product_schema(product, row.get("bands"))
        if (row.get("bands") != list(names) or row.get("units") != list(units)
                or row.get("dtype") != dtype.name or "nodata" not in row or row["nodata"] != nodata
                or row.get("validity") != "per_band_binary_mask"):
            raise ValueError(f"{key}: bands, units, type, nodata or validity contract mismatch")
        start, end = f"{year}-01-01", f"{year}-05-01"
        if row.get("window") != [start, end] or row.get("collection") != "Collection 2 Level 2":
            raise ValueError(f"{key}: unexpected acquisition window or collection")
        scenes = {}
        for scene in row["scenes"]:
            sid, sensor = scene["id"], scene["sensor"]
            acquired = date.fromisoformat(scene["date"]).isoformat()
            if not sid or sid in scenes or sensor not in variants[year, variant] or not start <= acquired < end:
                raise ValueError(f"{key}: invalid scene ID, sensor or date")
            scenes[sid] = (sensor, acquired)
        counts = Counter(sensor for sensor, _ in scenes.values())
        if set(counts) != set(variants[year, variant]) or dict(counts) != row.get("scene_count_by_sensor"):
            raise ValueError(f"{key}: sensor coverage or scene counts disagree")
        previous = inventory.setdefault((year, variant), scenes)
        if previous != scenes:
            raise ValueError(f"{key}: products cite different actual scene inventories")
        by_sensor = row.get("sensor_processing", {})
        if set(by_sensor) != set(counts):
            raise ValueError(f"{key}: incomplete sensor processing metadata")
        for sensor, process in by_sensor.items():
            masking = QA | ({"cirrus"} if sensor in ("LC08", "LC09") else set())
            optical = (1, 2, 3, 4, 5, 7) if sensor == "LT05" else (2, 3, 4, 5, 6, 7)
            if (not masking <= set(process.get("qa_excluded", [])) or process.get("preserve_water") is not True
                    or process.get("optical_bands") != [f"SR_B{i}" for i in optical]
                    or process.get("thermal_band") != ("ST_B6" if sensor == "LT05" else "ST_B10")
                    or process.get("reflectance_scale_offset") != [0.0000275, -0.2]
                    or process.get("kelvin_scale_offset") != [0.00341802, 149.0]):
                raise ValueError(f"{key}: unexpected {sensor} bands, scaling or masking")
        if product == "lulc" and row.get("class_codes") != {"1": "built-up", "2": "vegetation", "3": "agriculture/barren", "4": "water"}:
            raise ValueError(f"{key}: class legend mismatch")
        if product == "lulc" and not fixture:
            suffix = f"_{variant}" if year == 2025 else ""
            if (row["version"] != "lulc_v7" or row.get("producer_release_id") != "lulc_v7"
                    or row["asset_id"] != f"{V7_ROOT}/lulc_{year}{suffix}"):
                raise ValueError(f"{key}: only the seven canonical Parth lulc_v7 assets are accepted")
        records[key] = row
    expected = {(year, variant, product) for year, variant in variants for product in SCHEMA}
    if records.keys() != expected:
        raise ValueError(f"Missing release products: {sorted(expected - records.keys())}")
    primary_2025 = inventory.get((2025, "primary"), {})
    for name, sensor in (("l8_only", "LC08"), ("l9_only", "LC09")):
        if (2025, name) in inventory and primary_2025 and inventory[2025, name] != {
            sid: scene for sid, scene in primary_2025.items() if scene[0] == sensor
        }:
            raise ValueError(f"2025 {name}: scene IDs/dates must match the corresponding primary sensor subset")
    for (year, variant, product), row in records.items():
        if product != "stack" and row.get("source_stack_asset") != records[year, variant, "stack"]["asset_id"]:
            raise ValueError(f"{year}/{variant}/{product}: source stack identity mismatch")
    return release, records


def validate_arrays(arrays, product, grid, declared_bands=None):
    names, _, dtype, sentinel = product_schema(product, declared_bands)
    keys = set(names) | {f"mask_{name}" for name in names}
    if set(arrays) != keys:
        raise ValueError(f"{product}: missing or unexpected value/mask bands")
    values, masks = {}, {}
    for name in names:
        value, mask = arrays[name], arrays[f"mask_{name}"]
        if (value.shape != grid.shape or mask.shape != grid.shape or value.dtype != dtype
                or mask.dtype not in (np.dtype("uint8"), np.dtype("bool")) or not np.isin(mask, (0, 1)).all()):
            raise ValueError(f"{product}/{name}: invalid shape, type or binary mask")
        mask = mask.astype(bool)
        if not np.isfinite(value[mask]).all() or (sentinel is not None and np.any(mask & (value == sentinel))):
            raise ValueError(f"{product}/{name}: valid mask exposes nonfinite data or nodata")
        if not np.any(mask):
            raise ValueError(f"{product}/{name}: no valid observations anywhere on the grid")
        if product == "lulc":
            class_validity(value, mask, sentinel)
        values[name], masks[name] = value, mask
    return values, masks


def download_ee(row, grid, ee):
    """Read exact-grid rectangular strips, preserving each original per-band mask."""
    names, _, dtype, nodata = product_schema(row["product"], row["bands"])
    image = ee.Image(row["asset_id"])
    info = image.getInfo()
    if [band["id"] for band in info["bands"]] != list(names):
        raise ValueError(f"{row['asset_id']}: Earth Engine band names differ from manifest")
    for band in info["bands"]:
        if (band["crs"] != grid.crs or band["crs_transform"] != list(grid.affine)[:6]
                or band["dimensions"] != [grid.width, grid.height]):
            raise ValueError(f"{row['asset_id']}: Earth Engine grid differs from manifest")
    tags = info.get("properties", {})
    expected_tags = {key: row[key] for key in ("grid_id", "year", "variant")}
    if row.get("producer_release_id"):
        expected_tags["release_id"] = row["producer_release_id"]
    else:
        expected_tags["version"] = row["version"]
    for key, value in expected_tags.items():
        if tags.get(key) != value:
            raise ValueError(f"{row['asset_id']}: missing or conflicting Earth Engine property {key}")
    selected = image.select(list(names))
    masks = selected.mask().gt(0).rename([f"mask_{name}" for name in names]).unmask(0, False).toByte()
    packed = selected.unmask(nodata if nodata is not None else 0, False).addBands(masks)
    buffers = {name: np.empty(grid.shape, dtype=dtype) for name in names}
    buffers.update({f"mask_{name}": np.empty(grid.shape, dtype="uint8") for name in names})
    for start in range(0, grid.height, 100):
        height = min(100, grid.height-start)
        affine, _, _ = grid.window(row=start, height=height)
        url = packed.getDownloadURL(dict(crs=grid.crs, crs_transform=list(affine)[:6],
                                        dimensions=[grid.width, height], format="NPY"))
        with urlopen(url, timeout=120) as response:
            block = np.load(io.BytesIO(response.read()), allow_pickle=False)
        if block.shape != (height, grid.width) or set(block.dtype.names or ()) != set(buffers):
            raise ValueError(f"{row['asset_id']}: invalid structured NPY strip at row {start}")
        for name, dest in buffers.items():
            raw = block[name]
            if raw.dtype != dest.dtype:
                raise ValueError(f"{row['asset_id']}/{name}: unexpected NPY dtype {raw.dtype}")
            dest[start:start+height] = raw
    return buffers


def read_product(row, manifest, grid, ee=None):
    if ee is None:
        path = (manifest.parent / row["npz"]).resolve()
        if not path.is_file() or fingerprint(path) != row.get("sha256"):
            raise ValueError(f"{key_for(row)}: local source absent or checksum mismatch")
        with np.load(path, allow_pickle=False) as bundle:
            if len(bundle.files) != len(set(bundle.files)):
                raise ValueError(f"{key_for(row)}: duplicate array member")
            return validate_arrays(dict(bundle), row["product"], grid, row["bands"])
    return validate_arrays(download_ee(row, grid, ee), row["product"], grid, row["bands"])


def check_pixel_lineage(products, eligible, scene_count):
    stack, sm = products["stack"]
    qa, qm = products["qa"]
    env, em = products["env"]
    if "eligible" in qa:
        if (not np.isin(qa["eligible"][qm["eligible"]], (0, 1)).all()
                or not np.array_equal(qm["eligible"] & (qa["eligible"] == 1), eligible)):
            raise ValueError("Dayal QA eligible band differs from canonical pixel-centre membership")
    for band, support in (("n_opt", sm["red"]), ("n_temp", sm["lst_k"])):
        if np.any(eligible & (~qm[band] | (qa[band] > scene_count) | ((qa[band] > 0) != support))):
            raise ValueError(f"{band}: observation-count support disagrees with the stack")
    if any(np.any(eligible & (sm[band] != sm["red"])) for band in SCHEMA["stack"][0][:-1]):
        raise ValueError("Optical bands do not share their declared stack mask")
    support = eligible & sm["lst_k"]
    if np.any(support & ((stack["lst_k"] <= 0) | (env["lst_c"] >= 150))):
        raise ValueError("Thermal values conflict with the Kelvin/Celsius surface-temperature contract")
    if np.any(eligible & (sm["lst_k"] != em["lst_c"])) or not np.allclose(
        env["lst_c"][support], stack["lst_k"][support] - 273.15, rtol=0, atol=.001
    ):
        raise ValueError("Thermal mask or Celsius values disagree with common stack")
    if any(np.any(eligible & em[band] & ~sm["red"]) for band in ("ndvi", "ndbi", "ndwi")):
        raise ValueError("Index mask exposes pixels outside optical stack support")
