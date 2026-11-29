"""Normalize a dated Overpass snapshot into facility points and polygons."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

from pyproj import Transformer
import shapely
from shapely.geometry import LineString, Point, Polygon, mapping
from shapely.ops import polygonize

from analysis.change.grid import fingerprint, load_contract

from .release import staged_output, write_json

AMENITIES = {"school", "college", "university", "hospital", "clinic", "bus_station"}
TYPES = AMENITIES | {"bus_stop"}
ATTRIBUTION = "© OpenStreetMap contributors"
LICENSE_URL = "https://www.openstreetmap.org/copyright"


def facility_type(tags):
    amenity = tags.get("amenity")
    if amenity in AMENITIES:
        return amenity
    if tags.get("highway") == "bus_stop" or (
        tags.get("bus") == "yes" and tags.get("public_transport") in {"platform", "stop_position"}
    ):
        return "bus_stop"
    return None


def coordinates(points):
    return [(point["lon"], point["lat"]) for point in points]


def osm_geometry(element):
    kind = element["type"]
    if kind == "node":
        return Point(element["lon"], element["lat"])
    if kind == "way":
        points = coordinates(element.get("geometry", []))
        if len(points) >= 4 and points[0] == points[-1]:
            return Polygon(points)
        if len(points) >= 2 and facility_type(element.get("tags", {})) == "bus_stop":
            return LineString(points).interpolate(0.5, normalized=True)
        return None
    if kind != "relation" or element.get("tags", {}).get("type") != "multipolygon":
        return None
    rings = {"outer": [], "inner": []}
    for member in element.get("members", []):
        if member["type"] != "way" or member.get("role") not in rings:
            continue
        points = coordinates(member.get("geometry", []))
        if len(points) < 2:
            return None
        rings[member["role"]].append(LineString(points))
    outer, inner = (list(polygonize(rings[role])) for role in ("outer", "inner"))
    if not outer or (rings["inner"] and not inner):
        return None
    return shapely.union_all(outer).difference(shapely.union_all(inner))


def group_duplicates(rows):
    """Merge same-name/type outline representations and uniquely covered nodes."""
    by_name = {}
    for row in rows:
        name = " ".join(row["name"].casefold().split()) if row["name"] else ""
        if name:
            by_name.setdefault((row["facility_type"], name), []).append(row)
    discarded = set()
    for group in by_name.values():
        outlines = sorted((row for row in group if row["geometry"].geom_type != "Point"),
                          key=lambda row: (-row["geometry"].area, row["facility_id"]))
        kept = []
        for outline in outlines:
            geom = outline["geometry"]
            match = next((row for row in kept if row["geometry"].intersection(geom).area / geom.area >= 0.8),
                         None)
            if match is None:
                kept.append(outline)
            else:
                match["source_ids"].extend(outline["source_ids"])
                discarded.add(outline["facility_id"])
        for point in (row for row in group if row["geometry"].geom_type == "Point"):
            covering = [row for row in kept if row["geometry"].covers(point["geometry"])]
            if len(covering) == 1:
                covering[0]["source_ids"].extend(point["source_ids"])
                discarded.add(point["facility_id"])
    return [row for row in rows if row["facility_id"] not in discarded]


def normalize_snapshot(elements, aoi, crs):
    project = Transformer.from_crs(4326, crs, always_xy=True).transform
    to_wgs = Transformer.from_crs(crs, 4326, always_xy=True).transform
    rows, skipped, seen = [], Counter(), set()
    for element in elements:
        tags = element.get("tags", {})
        subtype = facility_type(tags)
        if subtype is None:
            skipped["unsupported_tags"] += 1
            continue
        source_id = f"osm:{element['type']}/{element['id']}"
        if source_id in seen:
            raise ValueError(f"Duplicate OSM identity in raw snapshot: {source_id}")
        seen.add(source_id)
        raw = osm_geometry(element)
        if (raw is None or raw.is_empty or not raw.is_valid
                or raw.geom_type not in {"Point", "Polygon", "MultiPolygon"}):
            skipped["invalid_or_unsupported_geometry"] += 1
            continue
        geom = shapely.transform(raw, project, interleaved=False)
        point = geom.representative_point()
        wgs_point = shapely.transform(point, to_wgs, interleaved=False)
        if not aoi.covers(wgs_point):
            skipped["anchor_outside_aoi"] += 1
            continue
        rows.append({"geometry": geom, "source_geometry": raw, "facility_id": source_id,
                     "facility_type": subtype, "name": tags.get("name") or tags.get("name:en"),
                     "source_ids": [source_id], "source_tags": tags})
    kept = group_duplicates(rows)
    skipped["duplicate_representation"] = len(rows) - len(kept)
    return [
        {"type": "Feature", "geometry": mapping(row["source_geometry"]),
         "properties": {"facility_id": row["facility_id"], "facility_type": row["facility_type"],
                        "name": row["name"], "source_ids": sorted(row["source_ids"]),
                        "source_tags": row["source_tags"]}}
        for row in sorted(kept, key=lambda row: row["facility_id"])
    ], dict(sorted(skipped.items()))


def prepare_inventory(snapshot, query, endpoint, output, *, fixture=False):
    payload = json.loads(snapshot.read_text())
    if payload.get("remark"):
        raise ValueError(f"Snapshot returned an Overpass remark: {payload['remark']}")
    metadata = payload["osm3s"]
    snapshot_at = datetime.fromisoformat(metadata["timestamp_osm_base"])
    if snapshot_at.tzinfo is None:
        raise ValueError("OSM snapshot timestamp must include a timezone")
    grid, aoi, _ = load_contract()
    features, skips = normalize_snapshot(payload["elements"], aoi, grid.crs)
    if not features:
        raise ValueError("Facility query produced no usable records")
    with staged_output(output) as stage:
        name = "facilities.geojson"
        shutil.copyfile(snapshot, stage / "overpass_snapshot.json")
        shutil.copyfile(query, stage / "query.overpassql")
        write_json(stage / name, {"type": "FeatureCollection", "attribution": ATTRIBUTION,
                                  "license_url": LICENSE_URL, "features": features})
        write_json(stage / "inventory_qa.json", {
            "scope": "Source inventory and geometry screening", "raw_elements": len(payload["elements"]),
            "facilities": len(features), "excluded_elements": skips,
            "by_type": dict(sorted(Counter(f["properties"]["facility_type"] for f in features).items())),
            "snapshot_at": snapshot_at.isoformat(), "is_fixture": fixture,
        })
        write_json(stage / "facility_manifest.json", {
            "source_id": "fixture-osm" if fixture else "OpenStreetMap",
            "version": snapshot_at.isoformat(), "is_fixture": fixture,
            "observation_date": snapshot_at.date().isoformat(), "source_snapshot_at": snapshot_at.isoformat(),
            "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
            "attribution": ATTRIBUTION, "license": "ODbL-1.0", "license_url": LICENSE_URL,
            "aoi_version": grid.aoi_version, "endpoint": endpoint, "query": query.read_text(),
            "query_path": "query.overpassql", "query_sha256": fingerprint(stage / "query.overpassql"),
            "snapshot_path": "overpass_snapshot.json", "snapshot_sha256": fingerprint(stage / "overpass_snapshot.json"),
            "path": name, "sha256": fingerprint(stage / name),
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--query", required=True, type=Path)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()
    prepare_inventory(args.snapshot, args.query, args.endpoint, args.output, fixture=args.fixture)


if __name__ == "__main__":
    main()
