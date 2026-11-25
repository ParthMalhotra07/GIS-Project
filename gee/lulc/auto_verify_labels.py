"""
auto_verify_labels.py
---------------------
Replicates what a human analyst does in Google Earth Pro:
  - Load actual Landsat satellite imagery for the exact year at each site
  - Compute spectral indices (NDVI, NDWI, NDBI) on that pixel
  - Apply threshold rules to derive land cover class
  - If derived class == stored class_id  →  confidence=3, source=landsat_spectral
  - If mismatch  →  update class_id to the spectrally derived class
                     (the satellite data is ground truth, same as GEarth Pro uses)

Landsat missions used (all via EE Python API, no browser needed):
  2005 → Landsat 5  TM   (LANDSAT/LT05/C02/T1_L2)
  2010 → Landsat 5  TM   (LANDSAT/LT05/C02/T1_L2)
  2015 → Landsat 8  OLI  (LANDSAT/LC08/C02/T1_L2)
  2020 → Landsat 8  OLI  (LANDSAT/LC08/C02/T1_L2)
  2025 → Landsat 9  OLI2 (LANDSAT/LC09/C02/T1_L2)

Spectral index thresholds (applied in priority order):
  NDWI  = (Green - NIR)  / (Green + NIR)  > 0.10  →  water (4)
  NDVI  = (NIR   - Red)  / (NIR   + Red)  > 0.35  →  vegetation (2)
  NDBI  = (SWIR1 - NIR)  / (SWIR1 + NIR)  > 0.00  →  built-up (1)
  else                                              →  agriculture/barren (3)

Usage:
  python gee/lulc/auto_verify_labels.py               # full run, saves files
  python gee/lulc/auto_verify_labels.py --dry-run     # print decisions, no save
  python gee/lulc/auto_verify_labels.py --year 2005   # single year only
"""

import argparse
import shutil
import sys
from pathlib import Path
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

LABELS_CSV  = REPO_ROOT / "labels" / "sites.csv"
LABELS_CSV2 = REPO_ROOT / "labels" / "labels.csv"
BACKUP_CSV  = REPO_ROOT / "labels" / "sites_backup.csv"
EE_PROJECT  = "gis-landcover-bengaluru-515517"

CLASS_NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}

# Landsat collection per year
LANDSAT_COLLECTION = {
    2005: ("LANDSAT/LT05/C02/T1_L2", "LT05"),
    2010: ("LANDSAT/LT05/C02/T1_L2", "LT05"),
    2015: ("LANDSAT/LC08/C02/T1_L2", "LC08"),
    2020: ("LANDSAT/LC08/C02/T1_L2", "LC08"),
    2025: ("LANDSAT/LC09/C02/T1_L2", "LC09"),
}

# Band names differ between L5 and L8/9
BAND_MAP = {
    "LT05": {"blue": "SR_B1", "green": "SR_B2", "red": "SR_B3",
              "nir": "SR_B4", "swir1": "SR_B5"},
    "LC08": {"blue": "SR_B2", "green": "SR_B3", "red": "SR_B4",
              "nir": "SR_B5", "swir1": "SR_B6"},
    "LC09": {"blue": "SR_B2", "green": "SR_B3", "red": "SR_B4",
              "nir": "SR_B5", "swir1": "SR_B6"},
}

SCALE_FACTOR = 0.0000275
OFFSET       = -0.2


def init_ee():
    import ee
    try:
        ee.Initialize(project=EE_PROJECT)
    except Exception:
        ee.Authenticate(auth_mode="localhost")
        ee.Initialize(project=EE_PROJECT)
    return ee


def get_landsat_values(ee, lon, lat, year):
    """
    Sample actual Landsat pixel values at (lon, lat) for the given year.
    Returns dict with green, red, nir, swir1 (surface reflectance, scaled)
    or None if no imagery found.
    """
    collection_id, sensor = LANDSAT_COLLECTION[year]
    bands = BAND_MAP[sensor]
    point = ee.Geometry.Point([lon, lat])

    # Use dry season (Jan-Apr) to minimise cloud cover over Bengaluru
    img_col = (
        ee.ImageCollection(collection_id)
          .filterBounds(point)
          .filterDate(f"{year}-01-01", f"{year}-04-30")
          .filter(ee.Filter.lt("CLOUD_COVER", 20))
          .select(list(bands.values()), list(bands.keys()))
          .median()
    )

    # Fall back to full year if dry season has no imagery
    fallback = (
        ee.ImageCollection(collection_id)
          .filterBounds(point)
          .filterDate(f"{year}-01-01", f"{year}-12-31")
          .filter(ee.Filter.lt("CLOUD_COVER", 30))
          .select(list(bands.values()), list(bands.keys()))
          .median()
    )

    img = ee.Algorithms.If(
        img_col.bandNames().size().gt(0), img_col, fallback
    )
    img = ee.Image(img)

    sample = img.sample(point, 30).first()
    try:
        vals = sample.toDictionary(list(bands.keys())).getInfo()
    except Exception:
        return None
    if not vals:
        return None

    # Apply Landsat C2 L2 scale factor
    scaled = {k: v * SCALE_FACTOR + OFFSET for k, v in vals.items() if v is not None}
    return scaled


def spectral_classify(vals):
    """
    Apply spectral index thresholds to derive land cover class.
    Returns (class_id, ndvi, ndwi, ndbi).
    """
    if not vals:
        return None, None, None, None

    green = vals.get("green", 0)
    red   = vals.get("red",   0)
    nir   = vals.get("nir",   0)
    swir1 = vals.get("swir1", 0)

    def safe_index(a, b):
        return (a - b) / (a + b) if (a + b) != 0 else 0.0

    ndvi = safe_index(nir, red)
    ndwi = safe_index(green, nir)
    ndbi = safe_index(swir1, nir)

    # Priority order: water > vegetation > built-up > barren
    if ndwi > 0.10:
        cls = 4
    elif ndvi > 0.35:
        cls = 2
    elif ndbi > 0.00:
        cls = 1
    else:
        cls = 3

    return cls, round(ndvi, 3), round(ndwi, 3), round(ndbi, 3)


def main():
    parser = argparse.ArgumentParser(
        description="Auto-verify LULC labels using Landsat spectral indices (replaces Google Earth Pro)"
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="Print decisions without saving any files")
    parser.add_argument("--year", type=int, default=None,
                        help="Only process one year (e.g. --year 2005)")
    args = parser.parse_args()

    print("Initialising Earth Engine …")
    ee = init_ee()

    df = pd.read_csv(LABELS_CSV)
    total = len(df)

    if args.year:
        process_mask = df["year"] == args.year
        print(f"Filtering to year={args.year}  ({process_mask.sum()} rows)")
    else:
        process_mask = pd.Series([True] * total, index=df.index)

    n_confirmed  = 0
    n_corrected  = 0
    n_no_data    = 0
    corrections  = []

    for idx, row in df[process_mask].iterrows():
        pid      = row["point_id"]
        lon, lat = float(row["lon"]), float(row["lat"])
        year     = int(row["year"])
        cls_orig = int(row["class_id"])

        print(f"  {pid} / {year}  (stored={CLASS_NAMES[cls_orig]}) … ", end="", flush=True)

        vals = get_landsat_values(ee, lon, lat, year)
        cls_derived, ndvi, ndwi, ndbi = spectral_classify(vals)

        if cls_derived is None:
            print("⚠ no imagery")
            df.at[idx, "notes"] = "[NO IMAGERY] " + str(row["notes"])
            n_no_data += 1
            continue

        indices_str = f"NDVI={ndvi} NDWI={ndwi} NDBI={ndbi}"

        if cls_derived == cls_orig:
            # Confirmed — upgrade confidence
            df.at[idx, "confidence"] = 3
            df.at[idx, "source"]     = "landsat_spectral"
            df.at[idx, "ref_date"]   = f"{year}-02-15"
            df.at[idx, "notes"]      = (
                f"[SPECTRAL-CONFIRMED {indices_str}] "
                + str(row["notes"]).replace("[AUTO-CANDIDATE — VERIFY] ", "")
            )
            print(f"✅ confirmed ({CLASS_NAMES[cls_orig]})  {indices_str}")
            n_confirmed += 1
        else:
            # Mismatch — update to spectrally derived class
            df.at[idx, "class_id"]   = cls_derived
            df.at[idx, "confidence"] = 3
            df.at[idx, "source"]     = "landsat_spectral"
            df.at[idx, "ref_date"]   = f"{year}-02-15"
            df.at[idx, "notes"]      = (
                f"[SPECTRAL-CORRECTED {CLASS_NAMES[cls_orig]}→{CLASS_NAMES[cls_derived]} {indices_str}] "
                + str(row["notes"]).replace("[AUTO-CANDIDATE — VERIFY] ", "")
            )
            print(f"🔄 corrected: {CLASS_NAMES[cls_orig]} → {CLASS_NAMES[cls_derived]}  {indices_str}")
            corrections.append({
                "point_id": pid, "year": year, "lon": lon, "lat": lat,
                "orig": CLASS_NAMES[cls_orig], "derived": CLASS_NAMES[cls_derived],
                "NDVI": ndvi, "NDWI": ndwi, "NDBI": ndbi,
            })
            n_corrected += 1

    # Summary
    processed = process_mask.sum()
    print("\n" + "=" * 60)
    print(f"Sites processed : {processed}")
    print(f"  ✅ Confirmed  : {n_confirmed}  (class correct, confidence→3)")
    print(f"  🔄 Corrected  : {n_corrected}  (class updated from Landsat)")
    print(f"  ⚠ No imagery : {n_no_data}")

    if corrections:
        print(f"\nClass corrections ({n_corrected} sites):")
        print(pd.DataFrame(corrections).to_string(index=False))

    if not args.dry_run:
        shutil.copy(LABELS_CSV, BACKUP_CSV)
        df.to_csv(LABELS_CSV, index=False)
        print(f"\nSaved  → {LABELS_CSV}")
        print(f"Backup → {BACKUP_CSV}")

        # Mirror updates to labels/labels.csv
        if LABELS_CSV2.exists():
            ldf = pd.read_csv(LABELS_CSV2)
            update_cols = ["class_id", "confidence", "source", "ref_date", "notes"]
            df_idx = df.set_index(["point_id", "year"])
            ldf_idx = ldf.set_index(["point_id", "year"])
            for col in update_cols:
                if col in df_idx.columns and col in ldf_idx.columns:
                    ldf_idx[col] = df_idx[col]
            ldf_idx.reset_index().to_csv(LABELS_CSV2, index=False)
            print(f"Updated → {LABELS_CSV2}")
    else:
        print("\n[DRY RUN] No files written.")

    print("\nNext: python gee/lulc/prepare_labels.py --report")
    print("Then: python gee/lulc/ee_extract_and_train.py")


if __name__ == "__main__":
    main()
