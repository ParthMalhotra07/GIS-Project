#!/usr/bin/env python3
"""Generate the Code Editor script that attaches LULC v8 map classes to the
accuracy sample. Run it only after reference_interpretation.csv is final, so
interpretation stays blind to the map.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "results/lulc/release/lulc_v8/accuracy_reference_v1"
ASSETS = ["lulc_2005", "lulc_2010", "lulc_2015", "lulc_2020", "lulc_2025_primary",
          "lulc_2025_l8_only", "lulc_2025_l9_only"]


def main() -> None:
    with (DIR / "sample.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    grid = json.loads((ROOT / "config/grid.json").read_text(encoding="utf-8"))
    points = [[r["ref_id"], int(r["cell_row"]), int(r["cell_col"])] for r in rows]
    js = f"""// Attach LULC v8 map classes to the map-blind accuracy sample (generated; do not edit).
// Paste into code.earthengine.google.com, Run, then run the export in Tasks.
// Points are placed at exact cell centres of the confirmed grid. Read-only.
var ROOT = 'projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/';
var CRS = '{grid["crs"]}';
var T = {json.dumps(grid["transform"])};
var proj = ee.Projection(CRS, T);
var P = {json.dumps(points)};
var fc = ee.FeatureCollection(P.map(function (p) {{
  var x = T[2] + (p[2] + 0.5) * T[0], y = T[5] + (p[1] + 0.5) * T[4];
  return ee.Feature(ee.Geometry.Point([x, y], CRS), {{ref_id: p[0], cell_row: p[1], cell_col: p[2]}});
}}));
var names = {json.dumps(ASSETS)};
var img = ee.Image.cat(names.map(function (n) {{ return ee.Image(ROOT + n).select('class_id').rename(n); }}));
var out = img.reduceRegions({{collection: fc, reducer: ee.Reducer.first(), crs: CRS, crsTransform: T}});
print('rows (expect {len(points)})', out.size());
Export.table.toDrive({{collection: out, description: 'lulc_v8_accuracy_map_classes', folder: 'GIS_screening',
  fileFormat: 'CSV', selectors: ['ref_id', 'cell_row', 'cell_col'].concat(names)}});
"""
    (DIR / "extract_map_classes_code_editor.js").write_text(js, encoding="utf-8")
    print("wrote extract_map_classes_code_editor.js")


if __name__ == "__main__":
    main()
