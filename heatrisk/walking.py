"""Export approximate 800 m Yellow Line pedestrian catchments using Valhalla and OSM."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pyproj import Transformer
from shapely import transform
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

from .data import ROOT
from .metro import TREAT_M, load_stations

ROUTER = "https://valhalla1.openstreetmap.de"
STATIONS = ROOT / "data/heatrisk/metro_stations.csv"
OUTPUT = ROOT / "web/data/walking_catchments.geojson"


def request(endpoint, query=""):
    headers = {"X-Client-Id": "gis-project-yellow-line-study", "User-Agent": "GIS-Project walking catchment study"}
    with urlopen(Request(f"{ROUTER}/{endpoint}{query}", headers=headers), timeout=45) as response:
        return json.load(response)


def catchment(payload, station):
    features = payload["features"]
    for feature in features:
        p = feature["properties"]
        if p.get("metric") != "distance" or p.get("contour") != TREAT_M / 1000:
            raise ValueError(f"Unexpected contour type for {station['name']}")
    geom = unary_union([shape(feature["geometry"]) for feature in features])
    if geom.geom_type not in ("Polygon", "MultiPolygon") or geom.is_empty or not geom.is_valid:
        raise ValueError(f"Missing or invalid contour for {station['name']}")
    project = Transformer.from_crs(4326, 32643, always_xy=True).transform
    polygon = transform(geom, project, interleaved=False)
    start = Point(station["x"], station["y"])
    # Allow numerical contour gridding and the router's snap from the station point.
    if polygon.distance(start) > 100 or not start.buffer(TREAT_M + 150).covers(polygon):
        raise ValueError(f"Implausible contour bounds for {station['name']}")
    area_km2 = polygon.area / 1_000_000
    return {"type": "Feature", "geometry": mapping(geom),
            "properties": {"station": station["name"], "distance_m": int(TREAT_M),
                           "origin_lon": float(station["lon"]), "origin_lat": float(station["lat"]),
                           "area_km2": round(area_km2, 4), "needs_entrance_review": area_km2 < 0.1}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    stations = [station for station in load_stations(STATIONS) if "yellow" in station["lines"]]
    status = request("status")
    features = []
    for station in stations:
        sleep(1.1)
        options = {"locations": [{"lat": float(station["lat"]), "lon": float(station["lon"])}],
                   "costing": "pedestrian", "contours": [{"distance": TREAT_M / 1000}],
                   "polygons": True, "generalize": 10}
        query = urlencode({"json": json.dumps(options, separators=(",", ":"))})
        payload = request("isochrone", "?" + query)
        features.append(catchment(payload, station))
    output = {"type": "FeatureCollection", "features": features,
              "source": {"router": ROUTER, "graph_status": status,
                         "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "attribution": "© OpenStreetMap contributors, ODbL",
                         "origin": "Mapped station points snapped by Valhalla, subject to entrance coverage"}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
