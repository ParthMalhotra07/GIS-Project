"""Cross-check formulas on Dayal's ready 2020 pilot stack (read-only)."""

import json
import sys
from pathlib import Path

import ee
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gee.thermal.export_env import PROJECT, derive_image

ASSET = f"projects/{PROJECT}/assets/pilot/v2/stack_2020"
ee.Initialize(project=PROJECT)
info = ee.data.getAsset(ASSET)
band_names = [band.get("id") for band in info.get("bands", [])]
expected = ["blue", "green", "red", "nir", "swir1", "swir2", "lst_k"]
if band_names != expected:
    raise RuntimeError(f"unexpected Dayal band order: {band_names}")

sites = pd.read_csv(ROOT / "labels" / "sites.csv").drop_duplicates("point_id")
chosen = sites[sites["point_id"].isin(["AC001", "AC002", "AC007"])].copy()
image = derive_image(ee.Image(ASSET))
samples = []
for row in chosen.itertuples(index=False):
    point = ee.Geometry.Point([float(row.lon), float(row.lat)])
    result = image.sample(
        region=point, scale=30,
        projection=ee.Projection("EPSG:32643", [30, 0, 785640, 0, -30, 1430340]),
        numPixels=1, geometries=True,
    ).first().getInfo()
    samples.append({"site": row.point_id, "values": result.get("properties") if result else None})

output = {
    "source_asset": ASSET,
    "source_dimensions": info["bands"][0]["grid"]["dimensions"],
    "source_transform": image.select("lst_c").projection().getInfo()["transform"],
    "derived_band_order": ["lst_c", "ndvi", "ndbi", "ndwi"],
    "sample_checks": samples,
    "source_is_pilot_window_only": True,
    "used_for_formula_crosscheck_not_full_grid_export": True,
}
out_path = ROOT / "results" / "thermal" / "dayal_2020_pilot_check.json"
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
print(json.dumps(output, indent=2))
