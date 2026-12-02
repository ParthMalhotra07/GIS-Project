"""Build dated Sentinel-2 examples from public COG windows (network required)."""
import argparse
import csv
import io
import json
import tempfile
from contextlib import ExitStack
from pathlib import Path

import numpy as np
import rasterio
import requests
from PIL import Image
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web/data"
SCENES = ("S2B_43PGQ_20200314_0_L2A", "S2A_43PGQ_20250315_0_L2A")
TYPES = ("hit", "miss", "false alarm")


def examples():
    forecast = json.loads((WEB / "hotspot_forecast.json").read_text())
    ranks = forecast["models"][forecast["selected"]]["ranks"]
    cells = {r["cell_id"]: r for r in csv.DictReader((ROOT / "results/heatrisk/v1/cells_heatrisk.csv").open())}
    cases = {key: [] for key in TYPES}
    for rank, cid, hot in sorted(zip(ranks, forecast["ids"], forecast["labels"])):
        cell = cells[cid]
        if float(cell["area_km2"]) != .09 or hot is None:
            continue
        key = ("hit" if hot else "false alarm") if rank <= 100 else ("miss" if hot else None)
        if key and len(cases[key]) < 2:
            block = (int(cell["row"])//10, int(cell["col"])//10)
            if all(old[0] != block for old in cases[key]):
                cases[key].append((block, cell))
    return [(key, cell) for key in TYPES for _, cell in cases[key]]


def dynamic_world_scenes(project, catalog):
    import ee
    ee.Initialize(project=project)
    scenes = []
    bands = ["water","trees","grass","flooded_vegetation","crops","shrub_and_scrub","built","bare","snow_and_ice"]
    for record in catalog:
        start = ee.Date(record["date"])
        matches = (ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1")
                   .filterDate(start, start.advance(1,"day"))
                   .filter(ee.Filter.stringEndsWith("system:index", "T43PGQ")))
        if matches.size().getInfo() != 1:
            raise ValueError("Expected one dated Dynamic World scene for " + record["item"])
        image = ee.Image(matches.first())
        record["dynamic_world_id"] = image.get("system:index").getInfo()
        confident = image.select(bands).reduce(ee.Reducer.max()).gte(0.6)
        scenes.append(image.select("label").updateMask(confident).unmask(255).toUint8())
    return scenes


def dynamic_world_patch(scenes, x, y, clear, out, cid):
    values = []
    for scene in scenes:
        url = scene.getDownloadURL({"format":"NPY","crs":"EPSG:32643",
                                    "crs_transform":[10,0,x,0,-10,y],"dimensions":[30,30]})
        response = requests.get(url,timeout=60)
        response.raise_for_status()
        data = np.load(io.BytesIO(response.content),allow_pickle=False)["label"]
        if data.shape != (30,30):
            raise ValueError("Dynamic World patch differs from requested footprint")
        values.append(data)
    early, late = values
    valid = clear & (early <= 8) & (late <= 8)
    vegetation = [1,2,3,4,5]
    lost = valid & np.isin(early, vegetation) & ~np.isin(late, vegetation)
    built = valid & (early != 6) & (late == 6)
    overlay = np.zeros((90,90,4),dtype=np.uint8)
    centre = overlay[30:60,30:60]
    centre[lost] = [255,44,157,190]
    centre[built] = [255,187,40,200]
    Image.fromarray(overlay).save(out/f"{cid}-dw.png")
    n = int(valid.sum())
    return {"valid":n,"loss":float(lost.sum()/n) if n>=720 else None,
            "built_gain":float(built.sum()/n) if n>=720 else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ee-project", help="Also export confidence-masked Dynamic World change using authenticated Earth Engine")
    args = parser.parse_args()
    grid = json.loads((ROOT/"config/grid.json").read_text())["transform"]
    catalog = []
    with tempfile.TemporaryDirectory(dir=WEB) as tmp, ExitStack() as stack:
        out = Path(tmp)
        stack.enter_context(rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="25",
                                         GDAL_HTTP_MAX_RETRY="2"))
        sources = []
        for item in SCENES:
            url = "https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/" + item
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
            meta = resp.json()
            src = [stack.enter_context(rasterio.open(meta["assets"][k]["href"])) for k in ("visual","scl")]
            if any(s.crs.to_epsg() != 32643 for s in src):
                raise ValueError("Unexpected scene grid")
            sources.append(src)
            catalog.append({"item":item,"date":meta["properties"]["datetime"][:10],"url":url})
        dw = dynamic_world_scenes(args.ee_project,catalog) if args.ee_project else None
        records = []
        for kind, cell in examples():
            cid = cell["cell_id"]
            x = grid[2] + int(cell["col"])*300
            y = grid[5] - int(cell["row"])*300
            bounds = (x-300,y-600,x+600,y+300)
            masks = []
            rgbs = []
            for rgb, scl in sources:
                def read(src, indexes):
                    return src.read(indexes, window=from_bounds(*bounds,src.transform),
                                    out_shape=(len(indexes),90,90),boundless=True,fill_value=0,
                                    resampling=Resampling.nearest)
                rgbs.append(read(rgb, [1,2,3]).transpose(1,2,0))
                masks.append(read(scl,[1])[0])
            clear = np.isin(masks[0],[4,5,6]) & np.isin(masks[1],[4,5,6])
            centre = np.s_[30:60,30:60]
            loss = (masks[0]==4) & (masks[1]==5) & clear
            overlay = np.zeros((90,90,4),dtype=np.uint8)
            overlay[centre][loss[centre]] = [255,44,157,190]
            n = int(clear[centre].sum())
            for year, pixels in zip((2020,2025),rgbs):
                pixels[~clear] = [55,62,71]
                Image.fromarray(pixels).save(out/f"{cid}-{year}.png")
            Image.fromarray(overlay).save(out/f"{cid}-overlay.png")
            records.append(dict(cell=cid,kind=kind,valid=n,total=900,
                                fraction=float(loss[centre].sum()/n) if n>=720 else None))
            if dw:
                records[-1]["dynamic_world"] = dynamic_world_patch(dw,x,y,clear[centre],out,cid)
        (out/"manifest.json").write_text(json.dumps({"scenes":catalog,"records":records},indent=2)+"\n")
        target = WEB/"change-patches"
        target.mkdir(exist_ok=True)
        for file in sorted(out.iterdir(),key=lambda p:p.name=="manifest.json"):
            file.replace(target/file.name)


if __name__ == "__main__":
    main()
