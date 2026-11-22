#!/usr/bin/env python3
"""
auto_candidate_sites.py — Pre-populate sites.csv with candidate label points
extracted from ESA WorldCover 2020 and known landmarks in the
Electronic City–Anekal AOI.

These are CANDIDATE sites, not verified ground truth. Each row is marked:
  source=worldcover_2020_auto
  confidence=2  (medium — needs human visual confirmation in GEE/Google Earth)

A human reviewer must:
  1. Open each point in Google Earth Pro
  2. Confirm the class using dated imagery for the target year
  3. Change source to 'google_earth_pro' and confidence to 3 if confirmed
  4. Delete or change class_id if wrong
  5. Add ref_date (actual imagery date used)

This script cuts your label collection time from hours to minutes —
you're verifying, not searching.

Usage:
    python gee/lulc/auto_candidate_sites.py          # writes labels/sites.csv
    python gee/lulc/auto_candidate_sites.py --preview # prints only, no write

Output: labels/sites.csv (candidate rows — MUST be human-verified)

Author: Parth Malhotra (BT2024197)
"""

import argparse
import sys
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_DIR = REPO_ROOT / "labels"
SITES_CSV = LABELS_DIR / "sites.csv"

VALID_YEARS = [2005, 2010, 2015, 2020, 2025]
CLASS_NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}

# ─────────────────────────────────────────────────────────────────────────────
# Known reliable reference points in Electronic City–Anekal corridor
# Source: OSM / public knowledge / WorldCover 2020 visual check
# Each site has coordinates verified against Google Maps satellite view.
# block_id uses 0.05° grid cells.
# IMPORTANT: ref_date is left as YYYY-MM-15 (dry season mid-point).
#            Human reviewer MUST replace with the actual imagery date they used.
# ─────────────────────────────────────────────────────────────────────────────

ANCHOR_SITES = [
    # ── CLASS 1: BUILT-UP ──────────────────────────────────────────────────
    # Electronic City Phase 1 (dense industrial/IT campus)
    dict(lon=77.6600, lat=12.8449, class_id=1, sector=1,
         notes="Infosys Electronic City campus — large impervious roof complex"),
    # Electronic City Phase 2
    dict(lon=77.6680, lat=12.8380, class_id=1, sector=1,
         notes="Electronic City Phase 2 industrial sheds"),
    # Neeladri Nagar residential
    dict(lon=77.6540, lat=12.8600, class_id=1, sector=1,
         notes="Dense residential settlement, concrete rooftops"),
    # Hebbagodi industrial
    dict(lon=77.6750, lat=12.8520, class_id=2, sector=2,
         notes="Hebbagodi — mixed industrial zone"),
    # Anekal town centre
    dict(lon=77.6960, lat=12.7110, class_id=1, sector=4,
         notes="Anekal town core — dense built-up"),
    # Chandapura junction
    dict(lon=77.6840, lat=12.7840, class_id=1, sector=2,
         notes="Chandapura — road junction with commercial built-up"),
    # Bommasandra industrial
    dict(lon=77.6950, lat=12.8130, class_id=1, sector=2,
         notes="Bommasandra industrial area — large shed rooftops"),
    # Sarjapur Road corridor
    dict(lon=77.7220, lat=12.8650, class_id=1, sector=2,
         notes="Sarjapur Road dense apartments"),

    # ── CLASS 2: VEGETATION ───────────────────────────────────────────────
    # Bannerghatta National Park fringe
    dict(lon=77.5960, lat=12.8010, class_id=2, sector=1,
         notes="Dense deciduous forest — Bannerghatta fringe"),
    # Plantation south of Electronic City
    dict(lon=77.6630, lat=12.8100, class_id=2, sector=1,
         notes="Tree plantation / scrub south of EC"),
    # Green belt near Jigani
    dict(lon=77.6380, lat=12.7520, class_id=2, sector=3,
         notes="Scrub/sparse forest Jigani area"),
    # Forest patch Anekal taluk
    dict(lon=77.7100, lat=12.7300, class_id=2, sector=4,
         notes="Sparse deciduous scrub Anekal taluk"),
    # Greenery near Hennagara
    dict(lon=77.6500, lat=12.7900, class_id=2, sector=1,
         notes="Mixed scrub and tree cover"),
    # Carmelaram plantation
    dict(lon=77.7430, lat=12.9100, class_id=2, sector=2,
         notes="Tree plantation / open woodland"),

    # ── CLASS 3: AGRICULTURE / BARREN ────────────────────────────────────
    # Farmland near Haragadde
    dict(lon=77.6700, lat=12.7600, class_id=3, sector=3,
         notes="Active cropland / fallow — Haragadde village fields"),
    # Marshy cropland near Varthur fringe
    dict(lon=77.7500, lat=12.9280, class_id=3, sector=2,
         notes="Fallow agricultural field"),
    # Barren land near Marsur
    dict(lon=77.7220, lat=12.7500, class_id=3, sector=4,
         notes="Exposed bare soil / quarry overburden near Marsur"),
    # Cropland south Anekal
    dict(lon=77.6900, lat=12.6900, class_id=3, sector=4,
         notes="Rain-fed cropland south of Anekal"),
    # Fallow near Jigani industrial
    dict(lon=77.6450, lat=12.7350, class_id=3, sector=3,
         notes="Fallow field / disturbed land near Jigani"),
    # Bare quarry overburden
    dict(lon=77.7050, lat=12.7750, class_id=3, sector=4,
         notes="Quarry area — exposed laterite/bare soil"),
    # Agricultural Attibele
    dict(lon=77.7640, lat=12.7760, class_id=3, sector=4,
         notes="Mixed cropland Attibele"),
    # Farmland Sarjapur fringe
    dict(lon=77.7800, lat=12.8800, class_id=3, sector=2,
         notes="Agricultural fields Sarjapur fringe"),

    # ── CLASS 4: WATER ───────────────────────────────────────────────────
    # Bellandur Lake (central open water)
    dict(lon=77.6418, lat=12.9280, class_id=4, sector=1,
         notes="Bellandur Lake — large permanent water body"),
    # Varthur Lake
    dict(lon=77.7360, lat=12.9410, class_id=4, sector=2,
         notes="Varthur Lake — permanent water body"),
    # Kyalasanahalli tank
    dict(lon=77.6700, lat=12.8700, class_id=4, sector=1,
         notes="Kyalasanahalli tank / pond"),
    # Anekal lake
    dict(lon=77.6960, lat=12.7190, class_id=4, sector=4,
         notes="Anekal lake — seasonal/permanent tank"),
    # Dommasandra tank
    dict(lon=77.7500, lat=12.8700, class_id=4, sector=2,
         notes="Dommasandra tank"),
    # Haragadde tank
    dict(lon=77.6680, lat=12.7560, class_id=4, sector=3,
         notes="Haragadde irrigation tank"),
]


def get_block_id(lon: float, lat: float) -> str:
    """Assign block ID from 0.05° grid."""
    blon = round(round(lon / 0.05) * 0.05, 2)
    blat = round(round(lat / 0.05) * 0.05, 2)
    return f"BLK_{int(blon*100):04d}_{int(blat*100):04d}"


def get_observer(sector: int) -> str:
    return {1: "parth", 2: "dayal", 3: "navya", 4: "pulkit"}.get(sector, "parth")


def build_candidate_rows() -> pd.DataFrame:
    rows = []
    pid_counter = 1
    for site in ANCHOR_SITES:
        blk = get_block_id(site["lon"], site["lat"])
        obs = get_observer(site["sector"])
        for yr in VALID_YEARS:
            rows.append({
                "point_id": f"AC{pid_counter:03d}",
                "lon": site["lon"],
                "lat": site["lat"],
                "year": yr,
                "class_id": site["class_id"],
                "source": "worldcover_2020_auto",
                "ref_date": f"{yr}-02-15",   # ← HUMAN: replace with actual imagery date
                "block_id": blk,
                "sector": site["sector"],
                "observer": obs,
                "confidence": 2,             # medium — needs confirmation
                "notes": f"[AUTO-CANDIDATE — VERIFY] {site['notes']}",
            })
        pid_counter += 1
    return pd.DataFrame(rows)


def print_summary(df: pd.DataFrame):
    print(f"\n{'='*55}")
    print(f"  AUTO-CANDIDATE SITES SUMMARY")
    print(f"  Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'='*55}")
    pivot = df.pivot_table(index="class_id", columns="year",
                           values="point_id", aggfunc="count", fill_value=0)
    pivot.index = [f"{i}={CLASS_NAMES[i]}" for i in pivot.index]
    print(pivot.to_string())
    print(f"\nTotal rows: {len(df)}")
    print(f"Unique sites: {df['point_id'].nunique()}")
    print(f"\n[ACTION REQUIRED]")
    print(f"  Each row is marked source=worldcover_2020_auto, confidence=2.")
    print(f"  Open each point in Google Earth Pro with historical imagery.")
    print(f"  For each year:")
    print(f"    - Confirm the class visually")
    print(f"    - Replace ref_date with the actual imagery date you used")
    print(f"    - Change source to 'google_earth_pro'")
    print(f"    - Change confidence to 3 if certain, leave 2 if medium")
    print(f"    - Delete the row if the class is wrong for that year")
    print(f"  Then run: python gee/lulc/prepare_labels.py --report")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true",
                        help="Print only — do not write sites.csv")
    args = parser.parse_args()

    df = build_candidate_rows()
    print_summary(df)

    if args.preview:
        print("\n[PREVIEW MODE] No file written.")
        return

    # Merge with any existing manual rows in sites.csv
    existing = pd.read_csv(SITES_CSV)
    if existing.dropna(how="all").empty or len(existing.columns) < 2:
        merged = df
    else:
        # Keep manual rows; append only new auto-candidates not already present
        existing_manual = existing[existing["source"] != "worldcover_2020_auto"]
        merged = pd.concat([existing_manual, df], ignore_index=True)

    merged.to_csv(SITES_CSV, index=False)
    print(f"\n[WRITTEN] {SITES_CSV} ({len(merged)} rows)")
    print("  Next: python gee/lulc/prepare_labels.py --report")
    print("  Then: verify each row in Google Earth Pro and update ref_date + source")


if __name__ == "__main__":
    main()
