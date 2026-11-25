"""
fix_water_sites.py
------------------
Fixes the 6 water anchor sites (AC023–AC028) whose coordinates were landing
on lake shores/fringe instead of open water.

Strategy (fully automated via EE Python API):
  For each water site:
    1. Load a cloud-free Landsat 8 median composite for 2020 (best coverage)
    2. Within a 1 km search radius, find pixels where NDWI > 0.25 (open water)
    3. Find the centroid of the largest connected water cluster
    4. Update lon/lat in sites.csv to the true water centroid
    5. Re-run spectral verification for all 5 years at the new coordinates

After running:
  - labels/sites.csv updated with corrected water coordinates
  - Re-runs auto_verify_labels.py for the 6 water sites only
  - Prints before/after coordinates for review

Usage:
  python gee/lulc/fix_water_sites.py
  python gee/lulc/fix_water_sites.py --dry-run    # show new coords without saving
"""

import argparse
import sys
from pathlib import Path
import pandas as pd
import subprocess

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

LABELS_CSV = REPO_ROOT / "labels" / "sites.csv"
EE_PROJECT = "gis-landcover-bengaluru-515517"
PYTHON     = sys.executable

# The 6 water anchor sites that failed — original coords are on fringe/shore
WATER_SITES = {
    "AC023": {"name": "Bellandur Lake",         "lon": 77.6418, "lat": 12.928},
    "AC024": {"name": "Varthur Lake",            "lon": 77.736,  "lat": 12.941},
    "AC025": {"name": "Kyalasanahalli tank",     "lon": 77.67,   "lat": 12.87},
    "AC026": {"name": "Anekal lake",             "lon": 77.696,  "lat": 12.719},
    "AC027": {"name": "Dommasandra tank",        "lon": 77.75,   "lat": 12.87},
    "AC028": {"name": "Haragadde irrigation tank","lon": 77.668, "lat": 12.756},
}

SEARCH_RADIUS_M = 1000   # search within 1 km of original coord
NDWI_THRESHOLD  = 0.25   # pixels above this are classified as water
LANDSAT_SCALE   = 30     # Landsat native resolution


def init_ee():
    import ee
    try:
        ee.Initialize(project=EE_PROJECT)
    except Exception:
        ee.Authenticate(auth_mode="localhost")
        ee.Initialize(project=EE_PROJECT)
    return ee


def find_water_centroid(ee, lon, lat, search_radius=SEARCH_RADIUS_M):
    """
    Search within search_radius metres of (lon, lat) for pixels where
    NDWI > NDWI_THRESHOLD using Landsat 8 2020 dry-season composite.
    Returns (new_lon, new_lat) of the centroid of the nearest water cluster,
    or (None, None) if no water pixels found.
    """
    point  = ee.Geometry.Point([lon, lat])
    region = point.buffer(search_radius)

    # Landsat 8 2020 dry-season (Jan-Apr) cloud-free median
    l8 = (
        ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
          .filterBounds(region)
          .filterDate("2020-01-01", "2020-04-30")
          .filter(ee.Filter.lt("CLOUD_COVER", 20))
          .select(["SR_B3", "SR_B5"], ["green", "nir"])
          .median()
          .multiply(0.0000275).add(-0.2)
    )

    # Fallback to full year if dry season sparse
    l8_full = (
        ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
          .filterBounds(region)
          .filterDate("2020-01-01", "2020-12-31")
          .filter(ee.Filter.lt("CLOUD_COVER", 30))
          .select(["SR_B3", "SR_B5"], ["green", "nir"])
          .median()
          .multiply(0.0000275).add(-0.2)
    )

    img = ee.Image(
        ee.Algorithms.If(l8.bandNames().size().gt(0), l8, l8_full)
    )

    ndwi = img.normalizedDifference(["green", "nir"]).rename("ndwi")
    water_mask = ndwi.gt(NDWI_THRESHOLD)

    # Find the centroid of water pixels within the search region
    # Use reduceToVectors to get vector polygons of connected water clusters
    water_vectors = (
        water_mask.selfMask()
                  .reduceToVectors(
                      geometry=region,
                      scale=LANDSAT_SCALE,
                      geometryType="centroid",
                      eightConnected=True,
                      maxPixels=1e6,
                  )
    )

    count = water_vectors.size().getInfo()
    if count == 0:
        return None, None

    # Pick the centroid closest to the original point
    nearest = (
        water_vectors
          .map(lambda f: f.set("dist",
               f.geometry().distance(point, 1)))
          .sort("dist")
          .first()
    )

    coords = nearest.geometry().coordinates().getInfo()
    return coords[0], coords[1]   # lon, lat


def main():
    parser = argparse.ArgumentParser(
        description="Fix water anchor site coordinates using EE water detection"
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="Print new coordinates without saving")
    args = parser.parse_args()

    print("Initialising Earth Engine …")
    ee = init_ee()

    df = pd.read_csv(LABELS_CSV)
    corrections = []

    for pid, info in WATER_SITES.items():
        orig_lon, orig_lat = info["lon"], info["lat"]
        name = info["name"]
        print(f"\n{pid}  {name}  ({orig_lon}, {orig_lat})")
        print(f"  Searching {SEARCH_RADIUS_M} m radius for NDWI > {NDWI_THRESHOLD} …")

        new_lon, new_lat = find_water_centroid(ee, orig_lon, orig_lat)

        if new_lon is None:
            print(f"  ⚠ No water pixels found — keeping original coords")
            continue

        dist_m = ((new_lon - orig_lon)**2 + (new_lat - orig_lat)**2)**0.5 * 111_000
        print(f"  ✅ Water centroid found: ({new_lon:.5f}, {new_lat:.5f})  "
              f"[moved {dist_m:.0f} m]")

        corrections.append({
            "point_id": pid,
            "orig_lon": orig_lon, "orig_lat": orig_lat,
            "new_lon": new_lon,   "new_lat": new_lat,
            "dist_m": round(dist_m, 1),
        })

        if not args.dry_run:
            mask = df["point_id"] == pid
            df.loc[mask, "lon"] = round(new_lon, 5)
            df.loc[mask, "lat"] = round(new_lat, 5)
            # Reset source/confidence so auto_verify re-processes them
            df.loc[mask, "source"]     = "worldcover_2020_auto"
            df.loc[mask, "confidence"] = 2
            df.loc[mask, "notes"]      = df.loc[mask, "notes"].str.replace(
                r"\[SPECTRAL-.*?\] ", "", regex=True
            )

    # Summary
    print("\n" + "=" * 60)
    if corrections:
        print(f"Coordinate corrections ({len(corrections)} water sites):")
        print(pd.DataFrame(corrections).to_string(index=False))
    else:
        print("No corrections made.")

    if not args.dry_run and corrections:
        df.to_csv(LABELS_CSV, index=False)
        print(f"\nSaved → {LABELS_CSV}")

        # Re-run spectral verification for ONLY the corrected water sites
        print("\nRe-running spectral verification for corrected water sites …")
        # We pass each corrected point_id — but auto_verify_labels processes by year,
        # so we just re-run it; it will re-verify all rows that have confidence=2
        rc = subprocess.run(
            [PYTHON, str(REPO_ROOT / "gee" / "lulc" / "auto_verify_labels.py")],
            cwd=REPO_ROOT
        )
        if rc.returncode != 0:
            print("⚠ auto_verify_labels.py returned non-zero — check output above")

        print("\nNext: python gee/lulc/ee_extract_and_train.py")
        print("Then: python gee/lulc/error_analysis.py")
    else:
        print("\n[DRY RUN] No files written.")


if __name__ == "__main__":
    main()

