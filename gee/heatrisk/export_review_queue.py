"""Export blind 30 m review tasks and a separately loaded comparison key."""
import csv
import json
from pathlib import Path

from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT/"results/lulc/release/lulc_v8/accuracy_reference_v1"
OUT = ROOT/"web/data"


def rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def main():
    sx, _, ox, _, sy, oy = json.loads((ROOT/"config/grid.json").read_text())["transform"]
    wgs = Transformer.from_crs(32643,4326,always_xy=True)
    maps = {r["ref_id"]: r for r in rows(REF/"map_classes.csv")}
    classes = {r["class_id"]: r["class_name"] for r in rows(ROOT/"config/classes.csv")}
    samples = {r["ref_id"]:r for r in rows(REF/"sample.csv")}
    tasks, key = [], {}
    for r in rows(REF/"reference_interpretation.csv"):
        ref, year = r["ref_id"], int(r["year"])
        sample = samples[ref]
        row,col = int(sample["cell_row"]),int(sample["cell_col"])
        corners = [wgs.transform(ox+sx*(col+dx),oy+sy*(row+dy)) for dx,dy in ((0,0),(1,0),(1,1),(0,1))]
        task = dict(ref=ref,year=year,cell=f"r{row//10:03}_c{col//10:03}",corners=corners,
                    capture=r["capture_date"],provider=r["provider"],sensor=r["sensor"],
                    zoom=int(r["view_zoom"]),release=int(r["wayback_release_id"]))
        id_ = f"{ref}/{year}"
        if id_ in key:
            raise ValueError(f"Duplicate task {id_}")
        tasks.append(task)
        label = maps[ref]["lulc_2025_primary" if year==2025 else f"lulc_{year}"]
        key[id_] = dict(ai=r["ref_class"],mapped=classes.get(label,"unavailable"))
    if len(key)!=2*len(samples):
        raise ValueError("Incomplete paired review queue")
    for name, payload in (("review-queue",tasks),("review-key",key)):
        (OUT/f"{name}.json").write_text(json.dumps(payload,separators=(",",":"))+"\n")


if __name__ == "__main__":
    main()
