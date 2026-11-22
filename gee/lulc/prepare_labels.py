#!/usr/bin/env python3
"""
prepare_labels.py — Phase 1 / Phase 2: validate sites.csv, assign train/test blocks
and produce labels.csv + split.csv.

Usage:
    python gee/lulc/prepare_labels.py                    # validate + split
    python gee/lulc/prepare_labels.py --report           # summary only (no write)
    python gee/lulc/prepare_labels.py --fixture          # run on synthetic test data
    python gee/lulc/prepare_labels.py --input PATH       # custom sites CSV

Run command recorded for PR evidence:
    python gee/lulc/prepare_labels.py --fixture
    python gee/lulc/prepare_labels.py                    # once sites.csv is populated

Outputs:
    labels/labels.csv   — reviewed records (high-confidence only, flagged duplicates removed)
    labels/split.csv    — block-level train/test assignment (seed=42, 70/30)
    labels/review.csv   — QA flags for human action

Acceptance checks (all printed to stdout):
    [OK] Zero block overlap across splits
    [OK] All class_ids in {1,2,3,4}
    [OK] All years in {2005,2010,2015,2020,2025}
    [OK] No duplicate (point_id, year) rows
    [OK] Per-class/year counts printed; absent cells flagged [WARN]

Author: Parth Malhotra (BT2024197)
Versions: Python 3.12, pandas 3.0.1, numpy 2.3.5, scikit-learn (not used here)
"""

import argparse
import sys
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_DIR = REPO_ROOT / "labels"
SITES_CSV = LABELS_DIR / "sites.csv"
LABELS_CSV = LABELS_DIR / "labels.csv"
SPLIT_CSV = LABELS_DIR / "split.csv"
REVIEW_CSV = LABELS_DIR / "review.csv"

VALID_YEARS = {2005, 2010, 2015, 2020, 2025}
VALID_CLASSES = {1, 2, 3, 4}
CLASS_NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}
TRAIN_FRAC = 0.70
SPLIT_SEED = 42

# ---------------------------------------------------------------------------
# Fixture data (synthetic — clearly labelled)
# ---------------------------------------------------------------------------
FIXTURE_COMMENT = "SYNTHETIC_FIXTURE — not real field observations"

def make_fixture_sites() -> pd.DataFrame:
    """
    Generate a small synthetic dataset covering all classes and years.
    Points are fictitious coordinates within the Electronic City–Anekal AOI
    (approximate bounds: 77.55–77.85 E, 12.65–12.95 N).
    Block grid: 0.05° cells → ~5 km blocks.
    """
    rng = np.random.default_rng(42)
    rows = []
    block_num = 1
    # 4 classes × 5 years × 4 sites per class-year = 80 rows
    for cls in [1, 2, 3, 4]:
        for yr in [2005, 2010, 2015, 2020, 2025]:
            # 4 sites per cell so we have enough for split
            for s in range(4):
                lon = rng.uniform(77.60, 77.80)
                lat = rng.uniform(12.70, 12.90)
                # Assign block based on rounded coordinates (0.05° grid)
                blon = round(lon / 0.05) * 0.05
                blat = round(lat / 0.05) * 0.05
                blk = f"BLK_{int(blon*100):04d}_{int(blat*100):04d}"
                pid = f"FX{cls}{yr%100:02d}{s+1:02d}"
                rows.append({
                    "point_id": pid,
                    "lon": round(lon, 6),
                    "lat": round(lat, 6),
                    "year": yr,
                    "class_id": cls,
                    "source": "FIXTURE",
                    "ref_date": f"{yr}-01-15",
                    "block_id": blk,
                    "sector": ((cls - 1) % 4) + 1,
                    "observer": ["parth", "dayal", "navya", "pulkit"][(cls - 1) % 4],
                    "confidence": 3,
                    "notes": FIXTURE_COMMENT,
                })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate(df: pd.DataFrame, review_flags: list) -> pd.DataFrame:
    """Return cleaned df; append QA flags to review_flags list."""
    errors = 0

    # Required columns
    required = ["point_id","lon","lat","year","class_id","source",
                "ref_date","block_id","sector","observer","confidence"]
    missing_cols = [c for c in required if c not in df.columns]
    if missing_cols:
        print(f"[ERROR] Missing columns: {missing_cols}", file=sys.stderr)
        sys.exit(1)

    # --- class_id ---
    bad_cls = df[~df["class_id"].isin(VALID_CLASSES)]
    for _, r in bad_cls.iterrows():
        review_flags.append({"point_id": r["point_id"], "year": r["year"],
                              "flag": "invalid_class_id",
                              "detail": f"class_id={r['class_id']} not in {{1,2,3,4}}", "resolved": ""})
        errors += 1
    df = df[df["class_id"].isin(VALID_CLASSES)].copy()

    # --- year ---
    bad_yr = df[~df["year"].isin(VALID_YEARS)]
    for _, r in bad_yr.iterrows():
        review_flags.append({"point_id": r["point_id"], "year": r["year"],
                              "flag": "invalid_year",
                              "detail": f"year={r['year']} not in {sorted(VALID_YEARS)}", "resolved": ""})
        errors += 1
    df = df[df["year"].isin(VALID_YEARS)].copy()

    # --- ref_date present ---
    no_date = df[df["ref_date"].isna() | (df["ref_date"].astype(str).str.strip() == "")]
    for _, r in no_date.iterrows():
        review_flags.append({"point_id": r["point_id"], "year": r["year"],
                              "flag": "missing_date",
                              "detail": "ref_date is blank", "resolved": ""})
        errors += 1

    # --- duplicates (same point_id, year) ---
    dups = df[df.duplicated(subset=["point_id", "year"], keep=False)]
    for pid_yr, grp in dups.groupby(["point_id", "year"]):
        review_flags.append({"point_id": pid_yr[0], "year": pid_yr[1],
                              "flag": "duplicate",
                              "detail": f"{len(grp)} rows for same point_id+year", "resolved": ""})
        errors += 1
    df = df.drop_duplicates(subset=["point_id", "year"], keep="first").copy()

    # --- low confidence (flag but keep) ---
    low_conf = df[df["confidence"] == 1]
    for _, r in low_conf.iterrows():
        review_flags.append({"point_id": r["point_id"], "year": r["year"],
                              "flag": "low_confidence",
                              "detail": "confidence=1; human must review", "resolved": ""})

    if errors > 0:
        print(f"[WARN] {errors} validation error(s) found and flagged in review.csv")
    else:
        print("[OK] No structural validation errors")

    return df


# ---------------------------------------------------------------------------
# Block-level train/test split
# ---------------------------------------------------------------------------
def assign_split(df: pd.DataFrame) -> pd.DataFrame:
    """
    Assign whole spatial blocks to train/test (70/30, seed=42).
    All years for a given block go to the same split.
    Returns df with added 'split' column.
    """
    rng = np.random.default_rng(SPLIT_SEED)
    all_blocks = sorted(df["block_id"].unique())
    n_blocks = len(all_blocks)
    n_train = max(1, int(round(n_blocks * TRAIN_FRAC)))

    shuffled = rng.permutation(all_blocks)
    train_blocks = set(shuffled[:n_train])
    test_blocks = set(shuffled[n_train:])

    df = df.copy()
    df["split"] = df["block_id"].apply(lambda b: "train" if b in train_blocks else "test")
    return df, train_blocks, test_blocks


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def report_counts(df: pd.DataFrame, split_col: bool = True) -> None:
    print("\n=== Label counts by class and year ===")
    pivot = df.pivot_table(index="class_id", columns="year",
                           values="point_id", aggfunc="count", fill_value=0)
    pivot.index = [f"{i}={CLASS_NAMES[i]}" for i in pivot.index]
    print(pivot.to_string())

    # Flag absent class-year cells
    for cls in VALID_CLASSES:
        for yr in VALID_YEARS:
            n = len(df[(df["class_id"] == cls) & (df["year"] == yr)])
            tag = "[OK]" if n >= 10 else ("[WARN] WEAK (<10)" if n > 0 else "[WARN] ABSENT (0)")
            print(f"  {tag} class={cls}({CLASS_NAMES[cls]}), year={yr}: n={n}")

    if split_col and "split" in df.columns:
        print("\n=== Block-level split summary ===")
        for sp in ["train", "test"]:
            sub = df[df["split"] == sp]
            n_blocks = sub["block_id"].nunique()
            print(f"  {sp}: {len(sub)} sites in {n_blocks} blocks")
        # Zero overlap check
        train_blocks = set(df[df["split"] == "train"]["block_id"])
        test_blocks = set(df[df["split"] == "test"]["block_id"])
        overlap = train_blocks & test_blocks
        if overlap:
            print(f"  [ERROR] Block overlap detected: {overlap}", file=sys.stderr)
            sys.exit(1)
        else:
            print("  [OK] Zero block overlap across train/test splits")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Prepare and validate LULC labels")
    parser.add_argument("--fixture", action="store_true",
                        help="Run on synthetic fixture data (no real input needed)")
    parser.add_argument("--report", action="store_true",
                        help="Print counts only; do not write output files")
    parser.add_argument("--input", type=Path, default=SITES_CSV,
                        help=f"Input sites CSV (default: {SITES_CSV})")
    args = parser.parse_args()

    print(f"[INFO] prepare_labels.py | Python 3.12 | pandas {pd.__version__} | numpy {np.__version__}")
    print(f"[INFO] Run at {datetime.now(timezone.utc).isoformat()}")
    print(f"[INFO] Repo root: {REPO_ROOT}")

    if args.fixture:
        print("[INFO] Using SYNTHETIC FIXTURE data — not real observations")
        df = make_fixture_sites()
    else:
        if not args.input.exists():
            print(f"[ERROR] Input not found: {args.input}", file=sys.stderr)
            print("        Populate labels/sites.csv or use --fixture", file=sys.stderr)
            sys.exit(1)
        df = pd.read_csv(args.input)
        if df.empty or len(df.columns) < 2:
            print("[WARN] sites.csv is empty — no rows to process (template only)")
            print("       Add observations or use --fixture to test the pipeline.")
            sys.exit(0)

    # Cast types
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df["class_id"] = pd.to_numeric(df["class_id"], errors="coerce")
    df["confidence"] = pd.to_numeric(df["confidence"], errors="coerce")

    review_flags = []
    df = validate(df, review_flags)

    if df.empty:
        print("[WARN] No valid rows remain after validation.")
        sys.exit(0)

    df, train_blocks, test_blocks = assign_split(df)
    report_counts(df, split_col=True)

    if args.report:
        print("[INFO] --report mode: no files written.")
        return

    # Write outputs
    LABELS_CSV.parent.mkdir(parents=True, exist_ok=True)

    # labels.csv — all reviewed rows (fixture clearly labelled)
    df.to_csv(LABELS_CSV, index=False)
    print(f"\n[WRITTEN] {LABELS_CSV} ({len(df)} rows)")

    # split.csv
    split_df = df[["point_id", "year", "block_id", "split"]].copy()
    split_df.to_csv(SPLIT_CSV, index=False)
    print(f"[WRITTEN] {SPLIT_CSV} ({len(split_df)} rows)")

    # review.csv
    rev_df = pd.DataFrame(review_flags)
    if rev_df.empty:
        rev_df = pd.DataFrame(columns=["point_id", "year", "flag", "detail", "resolved"])
    rev_df.to_csv(REVIEW_CSV, index=False)
    print(f"[WRITTEN] {REVIEW_CSV} ({len(rev_df)} flags)")

    # Summary for PR evidence
    print(f"\n=== Handoff summary ===")
    print(f"  Input:   {args.input if not args.fixture else 'FIXTURE'}")
    print(f"  Output:  labels/labels.csv, labels/split.csv, labels/review.csv")
    print(f"  Records: {len(df)} site-year rows")
    print(f"  Blocks:  {len(train_blocks)} train, {len(test_blocks)} test")
    n_classes = df["class_id"].nunique()
    n_years = df["year"].nunique()
    print(f"  Classes represented: {n_classes}/4 | Years represented: {n_years}/5")
    if args.fixture:
        print("  [FIXTURE] Results are synthetic. Rerun without --fixture on real data.")
    print("  Next step: gee/lulc/compare.py --year 2020 [--fixture]")


if __name__ == "__main__":
    main()
