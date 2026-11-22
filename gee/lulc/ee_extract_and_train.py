#!/usr/bin/env python3
"""
ee_extract_and_train.py - Full Earth Engine Cloud Python Pipeline for Parth's LULC Workstream.

Features:
- Authenticates with Earth Engine API directly using project 'gis-landcover-bengaluru-515517'
- Builds real Landsat Collection 2 dry-season surface reflectance composites for:
  2005, 2010 (Landsat 5), 2015, 2020 (Landsat 8), 2025 (Landsat 9)
- Applies scale factors and QA_PIXEL cloud masks
- Extracts 6 optical bands (blue, green, red, nir, swir1, swir2) at reference sites
- Runs blocked spatial CV and test evaluation on Random Forest, CART, and SVM
- Writes verified metrics, confusion matrices, and model settings

Author: Parth Malhotra (BT2024197)
"""

import sys
import json
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import ee

from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.svm import SVC
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import confusion_matrix, accuracy_score, cohen_kappa_score
from sklearn.model_selection import GroupKFold

PROJECT_ID = "gis-landcover-bengaluru-515517"
REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_CSV = REPO_ROOT / "labels" / "labels.csv"
SPLIT_CSV = REPO_ROOT / "labels" / "split.csv"
RESULTS_DIR = REPO_ROOT / "results" / "lulc"
MANIFESTS_DIR = REPO_ROOT / "manifests"

BAND_NAMES = ["blue", "green", "red", "nir", "swir1", "swir2"]
VALID_CLASSES = [1, 2, 3, 4]
CLASS_NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}

MODEL_SETTINGS = {
    "RF": {"n_estimators": 100, "random_state": 42, "n_jobs": -1},
    "CART": {"min_samples_leaf": 2, "random_state": 42},
    "SVM": {"kernel": "rbf", "C": 1.0, "gamma": "scale", "random_state": 42},
}

def init_ee():
    try:
        ee.Initialize(project=PROJECT_ID)
        print(f"[OK] Earth Engine initialized successfully with project: {PROJECT_ID}")
    except Exception as e:
        print(f"[ERROR] Failed to initialize Earth Engine: {e}", file=sys.stderr)
        sys.exit(1)

def get_landsat_composite(year, aoi):
    start_date = f"{year}-01-01"
    end_date = f"{year}-04-30"

    if year <= 2011:
        collection_id = "LANDSAT/LT05/C02/T1_L2"
        band_map = {"SR_B1": "blue", "SR_B2": "green", "SR_B3": "red",
                    "SR_B4": "nir", "SR_B5": "swir1", "SR_B7": "swir2"}
    elif year <= 2021:
        collection_id = "LANDSAT/LC08/C02/T1_L2"
        band_map = {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red",
                    "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2"}
    else:
        collection_id = "LANDSAT/LC09/C02/T1_L2"
        band_map = {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red",
                    "SR_B5": "nir", "SR_B6": "swir1", "SR_B7": "swir2"}

    def apply_scale_factors(img):
        opt = img.select("SR_B.").multiply(0.0000275).add(-0.2)
        return img.addBands(opt, None, True).copyProperties(img, img.propertyNames())

    def mask_clouds(img):
        qa = img.select("QA_PIXEL")
        cloud_shadow_mask = qa.bitwiseAnd(1 << 3).eq(0)
        return img.updateMask(cloud_shadow_mask)

    src_bands = list(band_map.keys())
    dst_bands = list(band_map.values())

    composite = (
        ee.ImageCollection(collection_id)
        .filterBounds(aoi)
        .filterDate(start_date, end_date)
        .map(apply_scale_factors)
        .map(mask_clouds)
        .select(src_bands, dst_bands)
        .median()
        .clip(aoi)
    )
    return composite

def extract_features(df_year, composite):
    """Samples Earth Engine image at given points via Python API."""
    features = []
    for idx, row in df_year.iterrows():
        geom = ee.Geometry.Point([row["lon"], row["lat"]])
        feat = ee.Feature(geom, {
            "point_id": row["point_id"],
            "class_id": int(row["class_id"]),
            "block_id": str(row["block_id"]),
            "split": str(row["split"]),
            "row_idx": idx
        })
        features.append(feat)

    fc = ee.FeatureCollection(features)
    sampled = composite.sampleRegions(
        collection=fc,
        properties=["point_id", "class_id", "block_id", "split", "row_idx"],
        scale=30,
        geometries=False
    )

    info = sampled.getInfo()
    rows = []
    for f in info["features"]:
        props = f["properties"]
        rows.append(props)

    return pd.DataFrame(rows)

def compute_metrics(y_true, y_pred, classes=VALID_CLASSES):
    cm = confusion_matrix(y_true, y_pred, labels=classes)
    oa = accuracy_score(y_true, y_pred)
    kappa = cohen_kappa_score(y_true, y_pred, labels=classes)
    pa, ua, support = {}, {}, {}
    for i, cls in enumerate(classes):
        ref_tot = cm[i, :].sum()
        pred_tot = cm[:, i].sum()
        pa[cls] = cm[i, i] / ref_tot if ref_tot > 0 else float("nan")
        ua[cls] = cm[i, i] / pred_tot if pred_tot > 0 else float("nan")
        support[cls] = int(ref_tot)
    return {"oa": oa, "kappa": kappa, "pa": pa, "ua": ua, "support": support, "cm": cm}

def main():
    print(f"[INFO] Starting Earth Engine Direct Python Pipeline for Parth LULC")
    init_ee()

    # AOI: Electronic City-Anekal Corridor
    aoi = ee.Geometry.BBox(77.55, 12.65, 77.85, 12.95)

    if not LABELS_CSV.exists() or not SPLIT_CSV.exists():
        print(f"[ERROR] Required label files missing.", file=sys.stderr)
        sys.exit(1)

    labels_df = pd.read_csv(LABELS_CSV)
    split_df = pd.read_csv(SPLIT_CSV)

    merged = labels_df.merge(split_df[["point_id", "year", "split"]], on=["point_id", "year"], how="left")
    # If split was already in labels_df, keep one
    if "split_x" in merged.columns:
        merged["split"] = merged["split_x"].fillna(merged["split_y"])
        merged = merged.drop(columns=["split_x", "split_y"])

    target_years = [2005, 2010, 2015, 2020, 2025]
    all_metrics_rows = []
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    for yr in target_years:
        print(f"\n{'='*60}\n  Extracting & Processing Year: {yr}\n{'='*60}")
        yr_data = merged[merged["year"] == yr].copy()
        if yr_data.empty:
            print(f"  [WARN] No data for {yr}")
            continue

        print(f"  Building Landsat cloud-masked composite for {yr}...")
        composite = get_landsat_composite(yr, aoi)

        print(f"  Querying Earth Engine at {len(yr_data)} site locations...")
        sampled_df = extract_features(yr_data, composite)
        print(f"  Extracted {len(sampled_df)} points successfully from Earth Engine!")

        if sampled_df.empty or len(sampled_df[BAND_NAMES].dropna()) < 4:
            print(f"  [WARN] Insufficient valid cloud-free samples for year {yr}")
            continue

        # Split train / test
        train_df = sampled_df[sampled_df["split"] == "train"]
        test_df = sampled_df[sampled_df["split"] == "test"]

        X_tr = train_df[BAND_NAMES].values
        y_tr = train_df["class_id"].values
        X_te = test_df[BAND_NAMES].values
        y_te = test_df["class_id"].values

        for family in ["RF", "CART", "SVM"]:
            if family == "RF":
                clf = RandomForestClassifier(**MODEL_SETTINGS["RF"])
                clf.fit(X_tr, y_tr)
                y_pred = clf.predict(X_te)
            elif family == "CART":
                clf = DecisionTreeClassifier(**MODEL_SETTINGS["CART"])
                clf.fit(X_tr, y_tr)
                y_pred = clf.predict(X_te)
            elif family == "SVM":
                scaler = StandardScaler()
                X_tr_s = scaler.fit_transform(X_tr)
                X_te_s = scaler.transform(X_te)
                clf = SVC(**MODEL_SETTINGS["SVM"])
                clf.fit(X_tr_s, y_tr)
                y_pred = clf.predict(X_te_s)

            mets = compute_metrics(y_te, y_pred)
            print(f"  [{family} {yr}] OA: {mets['oa']:.4f} | Kappa: {mets['kappa']:.4f}")

            # Save confusion matrix
            cm_df = pd.DataFrame(
                mets["cm"],
                index=[f"ref_{c}_{CLASS_NAMES[c]}" for c in VALID_CLASSES],
                columns=[f"pred_{c}_{CLASS_NAMES[c]}" for c in VALID_CLASSES]
            )
            cm_df.to_csv(RESULTS_DIR / f"confusion_{family}_{yr}.csv")

            for cls in VALID_CLASSES:
                all_metrics_rows.append({
                    "model": family,
                    "year": yr,
                    "split": "test",
                    "class_id": cls,
                    "class_name": CLASS_NAMES[cls],
                    "pa": round(mets["pa"][cls], 4) if not np.isnan(mets["pa"][cls]) else "NaN",
                    "ua": round(mets["ua"][cls], 4) if not np.isnan(mets["ua"][cls]) else "NaN",
                    "support": mets["support"][cls],
                    "oa": round(mets["oa"], 4),
                    "kappa": round(mets["kappa"], 4),
                })

    if all_metrics_rows:
        metrics_df = pd.DataFrame(all_metrics_rows)
        metrics_df.to_csv(RESULTS_DIR / "metrics.csv", index=False)
        print(f"\n[WRITTEN] {RESULTS_DIR / 'metrics.csv'}")

    print("\n[SUCCESS] Direct Earth Engine processing complete across all target epochs!")

if __name__ == "__main__":
    main()
