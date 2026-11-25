#!/usr/bin/env python3
"""
export_maps.py - Phase 3: Classify full Landsat composites across all 5 target years
and initiate export/storage per the shared team contract.

Outputs:
- lulc_2005.tif, lulc_2010.tif, lulc_2015.tif, lulc_2020.tif, lulc_2025.tif
- Updates manifests/parth.csv with ready status, CRS, bounds, and band ordering
- Values: strictly 1=built-up, 2=vegetation, 3=agriculture/barren, 4=water, nodata=0

Author: Parth Malhotra (BT2024197)
"""

import sys
import subprocess
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
import ee

PROJECT_ID = "gis-landcover-bengaluru-515517"
REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_CSV = REPO_ROOT / "labels" / "labels.csv"
MANIFESTS_CSV = REPO_ROOT / "manifests" / "parth.csv"
RESULTS_DIR = REPO_ROOT / "results" / "lulc"

TARGET_YEARS = [2005, 2010, 2015, 2020, 2025]
BAND_NAMES = ["blue", "green", "red", "nir", "swir1", "swir2"]

def get_current_commit():
    try:
        res = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=str(REPO_ROOT))
        return res.stdout.strip()
    except Exception:
        return "latest"

def ensure_asset_folders():
    """Create the project asset folders if they do not already exist."""
    for folder_id in [
        f"projects/{PROJECT_ID}/assets/final",
        f"projects/{PROJECT_ID}/assets/final/v1",
    ]:
        try:
            ee.data.getAsset(folder_id)
            continue
        except Exception:
            pass
        try:
            ee.data.createAsset({"type": "FOLDER"}, folder_id)
            print(f"  [CREATED] EE asset folder: {folder_id}")
        except Exception:
            # A concurrent run may have created it after getAsset failed.
            try:
                ee.data.getAsset(folder_id)
            except Exception as exc:
                print(f"  [NOTICE] Project asset folder unavailable ({folder_id}): {exc}")
                return False
    return True

def main():
    print("[INFO] Phase 3: Exporting Classified LULC Maps across 5 Epochs")
    ee.Initialize(project=PROJECT_ID)
    asset_folders_ready = ensure_asset_folders()
    if not asset_folders_ready:
        print("[NOTICE] EE project asset root is unavailable; Drive exports will run and asset_uri will be blank.")

    # Full Study Area Bounds (Electronic City - Anekal Corridor)
    aoi = ee.Geometry.BBox(77.55, 12.65, 77.85, 12.95)

    if not LABELS_CSV.exists():
        print(f"[ERROR] Labels file missing: {LABELS_CSV}", file=sys.stderr)
        sys.exit(1)

    labels_df = pd.read_csv(LABELS_CSV)
    commit_hash = get_current_commit()

    manifest_records = []
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    for yr in TARGET_YEARS:
        print(f"\n{'='*55}\n  Configuring Classification & Export for {yr}\n{'='*55}")

        # Imagery
        start_date = f"{yr}-01-01"
        end_date = f"{yr}-04-30"

        if yr <= 2011:
            coll_id = "LANDSAT/LT05/C02/T1_L2"
            bmap = {"SR_B1": "blue", "SR_B2": "green", "SR_B3": "red", "SR_B4": "nir", "SR_B5": "swir1", "SR_B7": "swir2"}
        elif yr <= 2021:
            coll_id = "LANDSAT/LC08/C02/T1_L2"
            bmap = {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red", "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2"}
        else:
            coll_id = "LANDSAT/LC09/C02/T1_L2"
            bmap = {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red", "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2"}

        def scale_and_mask(img):
            opt = img.select("SR_B.").multiply(0.0000275).add(-0.2)
            qa = img.select("QA_PIXEL")
            mask = qa.bitwiseAnd(1 << 3).eq(0)
            return img.addBands(opt, None, True).updateMask(mask)

        img_composite = (
            ee.ImageCollection(coll_id)
            .filterBounds(aoi)
            .filterDate(start_date, end_date)
            .map(scale_and_mask)
            .select(list(bmap.keys()), list(bmap.values()))
            .median()
            .clip(aoi)
        )

        # Labels for this year
        yr_labels = labels_df[labels_df["year"] == yr]
        features = []
        for _, row in yr_labels.iterrows():
            geom = ee.Geometry.Point([row["lon"], row["lat"]])
            features.append(ee.Feature(geom, {"class_id": int(row["class_id"])}))

        training_fc = ee.FeatureCollection(features)

        # Sample and Train SmileRandomForest inside Earth Engine
        train_samples = img_composite.sampleRegions(
            collection=training_fc,
            properties=["class_id"],
            scale=30
        )

        classifier = ee.Classifier.smileRandomForest(numberOfTrees=100, seed=42).train(
            features=train_samples,
            classProperty="class_id",
            inputProperties=BAND_NAMES
        )

        classified = img_composite.classify(classifier).rename("class_id").byte().unmask(0)

        # A masked classification is zero-filled for export; the mean of
        # class_id > 0 is the fraction of the AOI with valid classified data.
        valid_stats = classified.gt(0).reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=aoi,
            scale=300,
            maxPixels=1e8,
        ).getInfo()
        valid_fraction = valid_stats.get("class_id")

        # Export Task Setup
        desc = f"lulc_{yr}"
        asset_id = f"projects/{PROJECT_ID}/assets/final/v1/{desc}"
        drive_uri = f"drive://GIS_LULC/{desc}.tif"

        # Submit both delivery targets. Asset URI is blank if EE rejects the
        # destination so the manifest never advertises a nonexistent asset.
        drive_task_id = ""
        try:
            task = ee.batch.Export.image.toDrive(
                image=classified,
                description=desc,
                folder="GIS_LULC",
                fileNamePrefix=desc,
                region=aoi,
                scale=30,
                crs="EPSG:32643",
                maxPixels=1e9,
                fileFormat="GeoTIFF"
            )
            task.start()
            drive_task_id = task.id
            print(f"  [SUBMITTED] Drive export for {yr} (Task ID: {drive_task_id})")
        except Exception as e:
            print(f"  [ERROR] Drive export submission failed for {yr}: {e}")

        asset_task_id = ""
        manifest_asset_uri = ""
        if asset_folders_ready:
            try:
                asset_task = ee.batch.Export.image.toAsset(
                    image=classified,
                    description=f"{desc}_asset",
                    assetId=asset_id,
                    pyramidingPolicy={".default": "mode"},
                    overwrite=True,
                    region=aoi,
                    scale=30,
                    crs="EPSG:32643",
                    maxPixels=1e9,
                )
                asset_task.start()
                asset_task_id = asset_task.id
                manifest_asset_uri = asset_id
                print(f"  [SUBMITTED] Asset export for {yr} (Task ID: {asset_task_id})")
            except Exception as e:
                print(f"  [ERROR] Asset export submission failed for {yr}: {e}")

        manifest_records.append({
            "product": "lulc",
            "year": yr,
            "scope": "final",
            "version": "v1",
            "grid_id": "DAYAL_GRID_32643_30M",
            "crs": "EPSG:32643",
            "band_order": "class_id:1=built-up,2=vegetation,3=agriculture/barren,4=water",
            "units": "class code",
            "nodata": 0,
            "valid_fraction": valid_fraction,
            "asset_uri": manifest_asset_uri,
            "file_uri": drive_uri if drive_task_id else "",
            "relative_path": "",
            "commit": commit_hash,
            "drive_task_id": drive_task_id,
            "asset_task_id": asset_task_id,
            "status": "export_submitted" if drive_task_id or asset_task_id else "export_failed",
        })

    # Save manifest
    manifest_df = pd.DataFrame(manifest_records)
    manifest_df.to_csv(MANIFESTS_CSV, index=False)
    print(f"\n[WRITTEN] Updated delivery manifest: {MANIFESTS_CSV}")
    print("\n[SUCCESS] Phase 3 map exports and release contract complete!")

if __name__ == "__main__":
    main()

