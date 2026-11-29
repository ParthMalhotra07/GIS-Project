"""Build and reopen the shared analytical release contract."""

from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from affine import Affine
import pyarrow as pa
import pyarrow.parquet as pq
from shapely.geometry import shape

from analysis.change.audit import records
from analysis.change.grid import ROOT, Grid, fingerprint, load_contract
from analysis.change.lulc_inputs import YEARS

from .features import BANDS, CLASSES, SUPPORTS, UNITS, build_tables


FILES = ("cells.geojson", "cell_year.csv", "cell_period.parquet")


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows, fields):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


@contextmanager
def staged_output(output):
    """Reserve a new release path and clean up a failed write."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".upgrade-") as tmp:
        stage = Path(tmp)
        yield stage
        output.mkdir()
        try:
            for path in sorted(stage.iterdir(), key=lambda p: p.name.endswith("manifest.json")):
                path.replace(output / path.name)
        except BaseException:
            shutil.rmtree(output)
            raise


def check_identity(identity):
    release = identity["release_id"]
    fixture = identity["is_fixture"]
    if (not isinstance(fixture, bool) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", release)
            or fixture != release.startswith("fixture-") or not identity["grid_id"]):
        raise ValueError("Release IDs must use fixture- exclusively for fixture releases")


def source_inventory(config, config_path, grid, fixture):
    entries = {}
    expected = (2015, 2020) if config["scope"] == "pilot" else YEARS
    if fixture:
        expected = tuple(config["years"])
    if len(expected) < 2 or list(expected) != sorted(set(expected)) or any(type(y) is not int for y in expected):
        raise ValueError("At least two sorted unique integer observation years required")
    if set(config["sources"]) - {str(y) for y in expected}:
        raise ValueError("Sources include a year outside the selected scope")
    producer = {} if fixture else {
        name: records(ROOT / f"manifests/{owner}.csv") for name, owner in
        (("class_id", "parth"), ("env", "navya"))}
    for year in expected:
        entries[year] = {}
        for name, spec in config["sources"].get(str(year), {}).items():
            if (name not in BANDS or type(spec.get("is_fixture")) is not bool
                    or spec["is_fixture"] != fixture or spec.get("grid_id") != grid.source_grid_id
                    or spec.get("units") != UNITS[name] or not spec.get("version")
                    or not spec.get("observation_window")):
                raise ValueError(f"{year}/{name}: invalid source identity, units or observation window")
            path = (config_path.parent / spec["path"]).resolve()
            digest = fingerprint(path)
            if (not fixture or "sha256" in spec) and spec.get("sha256") != digest:
                raise ValueError(f"{year}/{name}: source checksum mismatch")
            item = {**spec, "path": str(path), "sha256": digest}
            if not fixture:
                kind = "class_id" if name == "class_id" else "env"
                matches = [row for row in producer[kind]
                           if row["year"] == str(year) and row["version"] == spec["version"]
                           and row["asset_uri"] == spec.get("source_id")
                           and row["grid_id"] == grid.source_grid_id and row["crs"] == grid.crs
                           and row["status"] in {"ready", "asset_grid_verified_drive_export_completed"} and row["scope"] == "final"]
                if len(matches) != 1:
                    raise ValueError(f"{year}/{name}: source is not uniquely bound to a ready producer row")
                item["producer_manifest_row"] = matches[0]
            entries[year][name] = item
    return entries


def hotspot_inventory(spec, config_path, grid, entries, fixture):
    if spec is None:
        return {}, None
    path = (config_path.parent / spec["path"]).resolve()
    run = (config_path.parent / spec["run_path"]).resolve()
    run_hash = fingerprint(run)
    if spec.get("run_sha256") != run_hash:
        raise ValueError("Hotspot run checksum mismatch")
    provenance = json.loads(run.read_text())
    digest = fingerprint(path)
    if (provenance.get("grid_id") != grid.grid_id or provenance.get("is_fixture", False) is not fixture
            or provenance.get("output_sha256", {}).get("annual_cells.csv") != digest):
        raise ValueError("Hotspot source identity or provenance mismatch")
    input_refs = provenance["input_references"]
    for year, layers in entries.items():
        if str(year) not in input_refs:
            continue
        if layers.get("lst_c", {}).get("sha256") != input_refs[str(year)]["sha256"]:
            raise ValueError(f"Hotspot LST provenance differs in {year}")
    data = {}
    for row in read_csv(path):
        year = int(row["year"])
        if year not in entries:
            continue
        key = (row["cell_id"], year)
        if (key in data or str(year) not in input_refs or
                row["hot"] not in ("", "True", "False")):
            raise ValueError(f"Duplicate hotspot key, unbound year or invalid flag: {key}")
        data[key] = {"hot": {"": None, "True": True, "False": False}[row["hot"]],
                     "z": float(row["z"]) if row["z"] else None,
                     "p_upper": float(row["p_upper"]) if row["p_upper"] else None,
                     "inference_status": row["inference_status"]}
    return data, {**spec, "path": str(path), "run_path": str(run), "sha256": digest,
                  "run_id": provenance["run_id"], "method": provenance["significance"]}


def build_release(config_path, output):
    config_path = Path(config_path)
    config = json.loads(config_path.read_text())
    fixture = config["is_fixture"]
    scope = config["scope"]
    if scope not in {"pilot", "final", "fixture"} or fixture != (scope == "fixture"):
        raise ValueError("Invalid release scope")
    if fixture:
        spec = config["grid"]
        grid = Grid(spec["source_grid_id"], spec["aoi_version"], spec["crs"],
                    Affine(*spec["transform"]), spec["width"], spec["height"])
        if not grid.source_grid_id.startswith("fixture-"):
            raise ValueError("Fixture grid must use a fixture- source grid ID")
        aoi, domain = shape(config["aoi_wgs84"]), None
    else:
        grid, aoi, canonical = load_contract()
        domain = ({key: canonical["pilot_grid"][key] for key in ("height", "width")} |
                  {axis: canonical["pilot_grid"][f"{axis}_offset"] for axis in ("row", "col")}
                  if scope == "pilot" else None)
    identity = {"release_id": config["release_id"], "grid_id": grid.grid_id, "is_fixture": fixture}
    check_identity(identity)
    sources = source_inventory(config, config_path, grid, fixture)
    hotspots, hotspot_source = hotspot_inventory(config.get("hotspots"), config_path, grid, sources, fixture)
    geometry, annual, periods = build_tables(grid, aoi, identity, sources, domain, hotspots)
    periods = pa.Table.from_pylist(periods, schema=pa.schema([
        (name, pa.bool_() if name == "is_fixture" else
         pa.int64() if name in ("period_start", "period_middle", "period_end", "joint_valid_pixels") else
         pa.string() if name in ("release_id", "grid_id", "cell_id", "support_id", "unavailable_reason")
         else pa.float64())
        for name in dict.fromkeys(key for row in periods for key in row)
    ]))
    with staged_output(output) as stage:
        write_json(stage / FILES[0], {"type": "FeatureCollection", "features": geometry})
        write_csv(stage / FILES[1], annual, list(annual[0]))
        pq.write_table(periods, stage / FILES[2])
        write_json(stage / "release_manifest.json", {
            **identity, "schema_version": 1, "scope": scope, "years": list(sources),
            "source_grid_id": grid.source_grid_id, "crs": grid.crs, "affine": list(grid.affine)[:6],
            "domain": domain, "units": UNITS | {"area": "m2", "fraction": "1"},
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "code_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "implementation_sha256": {p.name: fingerprint(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
            "config_sha256": fingerprint(config_path),
            "canonical_config_sha256": {} if fixture else {
                name: fingerprint(ROOT / "config" / name)
                for name in ("grid.json", "classes.csv", "aoi.geojson")},
            "sources": sources, "hotspot_source": hotspot_source,
            "method": "canonical centre-eligible pixels weighted by exact projected AOI intersection",
            "validation_status": "experimental" if fixture else "not_evaluated",
            "features": {"G00": "experimental" if fixture else "not_evaluated", "F01": "not_evaluated"},
            "row_counts": {"cells": len(geometry), "cell_year": len(annual), "cell_period": periods.num_rows},
            "files": {name: fingerprint(stage / name) for name in FILES},
        })
        load_release(stage)


def load_release(path):
    path = Path(path)
    manifest = json.loads((path / "release_manifest.json").read_text())
    check_identity(manifest)
    if manifest.get("schema_version") != 1 or set(manifest["files"]) != set(FILES):
        raise ValueError("Unknown release schema")
    for name, digest in manifest["files"].items():
        if fingerprint(path / name) != digest:
            raise ValueError(f"Release checksum mismatch: {name}")
    features = json.loads((path / FILES[0]).read_text())["features"]
    annual = read_csv(path / FILES[1])
    periods = pq.read_table(path / FILES[2]).to_pylist()
    identity = {key: manifest[key] for key in ("grid_id", "release_id", "is_fixture")}

    def keys(rows, fields, csv_rows=False):
        result = set()
        for row in rows:
            expected = {**identity, "is_fixture": str(identity["is_fixture"])} if csv_rows else identity
            if any(row.get(key) != wanted for key, wanted in expected.items()):
                raise ValueError("Mixed grid, release or fixture identity")
            key = tuple(row[field] for field in fields)
            if key in result:
                raise ValueError(f"Duplicate release key: {key}")
            result.add(key)
        return result

    cells = keys([feature["properties"] for feature in features], ("cell_id",))
    if not cells or any(not shape(feature["geometry"]).is_valid or
                        feature["properties"]["area_in_aoi_m2"] <= 0 for feature in features):
        raise ValueError("Invalid release geometry")
    years = manifest["years"]
    if manifest["row_counts"] != {"cells": len(features), "cell_year": len(annual), "cell_period": len(periods)}:
        raise ValueError("Manifest row counts disagree with release tables")
    annual_keys = keys(annual, ("cell_id", "year"), csv_rows=True)
    if annual_keys != {(cell, str(year)) for (cell,) in cells for year in years}:
        raise ValueError("Invalid cell-year footprint")
    period_keys = keys(periods, ("cell_id", "period_start", "period_end", "support_id"))
    expected_periods = {(start, end, basis) for start, end in zip(years, years[1:]) for basis in SUPPORTS[:2]}
    expected_periods.update((start, end, "lulc_triple") for start, end in zip(years, years[2:]))
    if period_keys != {(cell, *period) for (cell,) in cells for period in expected_periods}:
        raise ValueError("Invalid cell-period footprint")
    for row in annual:
        values = [row[f"{name}_frac"] for name in CLASSES]
        if any(values):
            fractions = list(map(float, values))
            if not all(0 <= value <= 1 for value in fractions) or abs(sum(fractions) - 1) > 1e-9:
                raise ValueError("Invalid annual class fractions")
    middle = {(start, end): mid for start, mid, end in zip(years, years[1:], years[2:])}
    for row in periods:
        basis = row["support_id"]
        expected_middle = middle.get((row["period_start"], row["period_end"])) if basis == "lulc_triple" else None
        if row["period_middle"] != expected_middle:
            raise ValueError("Invalid middle observation for period support")
        coverage = row["joint_valid_frac"]
        if coverage is not None and not 0 <= coverage <= 1:
            raise ValueError("Invalid joint coverage")
        endpoints = ("start", "middle", "end") if basis == "lulc_triple" else ("start", "end")
        for endpoint in endpoints:
            fractions = [row[f"{endpoint}_{name}_frac"] for name in CLASSES]
            if coverage:
                if any(v is None or not 0 <= v <= 1 for v in fractions) or abs(sum(fractions) - 1) > 1e-9:
                    raise ValueError("Invalid period class fractions")
            elif any(v is not None for v in fractions):
                raise ValueError("Class fractions present without joint support")
    return manifest, features, annual, periods
