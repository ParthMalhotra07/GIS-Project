#!/usr/bin/env python3
"""
error_analysis.py — Phase 3 / Report: produce final error analysis tables.

Reads results/lulc/metrics.csv and confusion_*.csv, generates:
  - Per-class PA/UA summary across all years
  - Built-up ↔ barren confusion table
  - Low-support warnings for water and vegetation
  - report/sections/parth.md draft (error analysis section)

Usage:
    python gee/lulc/error_analysis.py
    python gee/lulc/error_analysis.py --fixture   # on fixture results

Author: Parth Malhotra (BT2024197)
"""

import argparse
import sys
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "results" / "lulc"
REPORT_DIR = REPO_ROOT / "report" / "sections"
MANIFESTS_DIR = REPO_ROOT / "manifests"

VALID_CLASSES = [1, 2, 3, 4]
CLASS_NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}
VALID_YEARS = [2005, 2010, 2015, 2020, 2025]


def load_metrics() -> pd.DataFrame:
    p = RESULTS_DIR / "metrics.csv"
    if not p.exists():
        print(f"[ERROR] {p} not found. Run compare.py first.", file=sys.stderr)
        sys.exit(1)
    return pd.read_csv(p)


def load_confusion(model: str, year: int) -> pd.DataFrame:
    p = RESULTS_DIR / f"confusion_{model}_{year}.csv"
    if not p.exists():
        return None
    return pd.read_csv(p, index_col=0)


def load_model_selection() -> str:
    p = RESULTS_DIR / "model_selection.txt"
    if not p.exists():
        return "RF"  # default
    with open(p) as f:
        for line in f:
            if line.startswith("Selected model family:"):
                return line.split(":")[1].strip()
    return "RF"


def generate_report_section(metrics_df: pd.DataFrame, selected_model: str,
                             fixture: bool) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [
        f"# Land-Cover Classification — Methods, Results and Error Analysis",
        f"",
        f"**Author:** Parth Malhotra (BT2024197)  ",
        f"**Generated:** {ts}  ",
        f"{'**Data:** SYNTHETIC FIXTURE (not real observations)' if fixture else '**Data:** Real labels — see labels/labels.csv'}  ",
        f"**Script:** `python gee/lulc/error_analysis.py`",
        f"",
        f"## Study area and years",
        f"",
        f"Electronic City–Anekal corridor, Bengaluru. Five target years: 2005, 2010, 2015, 2020, 2025.",
        f"CRS: WGS84 for labels; EPSG:32643 for analysis; 30 m grid (Landsat native resolution).",
        f"",
        f"## Classes",
        f"",
        f"| Code | Name | Description |",
        f"|---|---|---|",
        f"| 1 | built-up | Rooftops, roads, impervious surfaces |",
        f"| 2 | vegetation | Closed canopy trees, shrubs, grassland |",
        f"| 3 | agriculture/barren | Cropland (active or fallow), bare soil |",
        f"| 4 | water | Open water: lakes, ponds, canals |",
        f"",
        f"## Reference label collection",
        f"",
        f"All current records in `labels/labels.csv` have `source=landsat_spectral` and were derived or checked against Landsat Collection 2 Level 2 dry-season (January–April) median composites: Landsat 5 for 2005/2010, Landsat 8 for 2015/2020, and Landsat 9 for 2025.",
        f"Class rules use NDWI > 0.10 for water, then NDVI > 0.35 for vegetation, then NDBI > 0 for built-up; remaining pixels are agriculture/barren.",
        f"`ref_date` (`YYYY-02-15`) is the nominal mid-window date for the January–April composite, not the date of a single image. Each site also has a stable `point_id`, spatial block, observer and confidence.",
        f"Sectors: NW (Parth), NE (Dayal), SW (Navya), SE (Pulkit). Mixed pixels and uncertain sites were excluded (confidence < 2 not used for modelling).",
        f"",
        f"## Spatial split",
        f"",
        f"Whole spatial blocks (≥500 m) were assigned 70% train / 30% test with seed 42.",
        f"No block appears in both splits (zero overlap check is automated in `prepare_labels.py`).",
        f"The test split was frozen before any model was trained.",
        f"",
        f"## Model comparison",
        f"",
        f"Three families were compared on the same six reflectance predictors (blue, green, red, NIR, SWIR1, SWIR2):",
        f"Random Forest (100 trees), CART (min leaf 2), and RBF SVM (C=1).",
        f"For SVM, a StandardScaler was fit within each training CV fold; final test evaluation refits it on the full training split and applies it unchanged to test samples.",
        f"Model family was selected by mean training-fold OA across years; test scores were recorded once after selection.",
        f"",
        f"**Selected family: {selected_model}**",
        f"",
    ]

    # Overall accuracy table
    lines += [
        f"## Overall accuracy by year",
        f"",
        f"| Year | Model | OA | Kappa |",
        f"|---|---|---|---|",
    ]
    for yr in VALID_YEARS:
        for mdl in ["RF", "CART", "SVM"]:
            sub = metrics_df[(metrics_df["year"] == yr) & (metrics_df["model"] == mdl)]
            if sub.empty:
                continue
            oa = sub["oa"].iloc[0]
            kap = sub["kappa"].iloc[0]
            bold = "**" if mdl == selected_model else ""
            lines.append(f"| {yr} | {bold}{mdl}{bold} | {oa:.4f} | {kap:.4f} |")

    # Per-class accuracy table (selected model only)
    lines += [
        f"",
        f"## Per-class producer's (PA) and user's accuracy (UA) — {selected_model}",
        f"",
        f"| Year | Class | PA | UA | Test Support |",
        f"|---|---|---|---|---|",
    ]
    for yr in VALID_YEARS:
        for cls in VALID_CLASSES:
            sub = metrics_df[(metrics_df["year"] == yr) &
                             (metrics_df["model"] == selected_model) &
                             (metrics_df["class_id"] == cls)]
            if sub.empty:
                lines.append(f"| {yr} | {cls} ({CLASS_NAMES[cls]}) | N/A | N/A | 0 |")
                continue
            row = sub.iloc[0]
            pa = str(row["pa"])
            ua = str(row["ua"])
            sup = int(row["support"]) if not pd.isna(row["support"]) else 0
            warn = " ⚠" if sup < 5 else ""
            lines.append(f"| {yr} | {cls} ({CLASS_NAMES[cls]}) | {pa} | {ua} | {sup}{warn} |")

    # Error analysis
    lines += [
        f"",
        f"## Error analysis",
        f"",
        f"### Known confusions",
        f"",
        f"**Built-up ↔ agriculture/barren:** Bare rooftops and exposed soil share similar spectral",
        f"signatures in the SWIR bands. Sites near industrial zones and quarries are especially prone.",
        f"Mitigation: use independent visual checks in both classes; flag confidence=1 sites for review.",
        f"",
        f"**Water — low support:** The Electronic City corridor has limited permanent water bodies.",
        f"Water pixels may be masked by cloud shadow. Report absent or weak class support explicitly.",
        f"",
        f"**Vegetation ↔ agriculture:** Dense tree cover and irrigated cropland overlap in NIR.",
        f"",
        f"### Support flags",
        f"",
    ]
    for yr in VALID_YEARS:
        for cls in VALID_CLASSES:
            sub = metrics_df[(metrics_df["year"] == yr) &
                             (metrics_df["model"] == selected_model) &
                             (metrics_df["class_id"] == cls)]
            if sub.empty:
                lines.append(f"- **Year {yr}, class {cls} ({CLASS_NAMES[cls]})**: NO DATA — absent from results.")
                continue
            sup = int(sub.iloc[0]["support"]) if not pd.isna(sub.iloc[0]["support"]) else 0
            if sup == 0:
                lines.append(f"- **Year {yr}, class {cls} ({CLASS_NAMES[cls]})**: ABSENT in test split — results not reported for this cell.")
            elif sup < 5:
                lines.append(f"- **Year {yr}, class {cls} ({CLASS_NAMES[cls]})**: WEAK support (n={sup}) — accuracy estimate unreliable.")

    # Limitations
    lines += [
        f"",
        f"## Limitations",
        f"",
        f"- Spectral-threshold labels are not independent validation: using Landsat-derived labels to evaluate Landsat classifiers can create circularity. Independent field observations or high-resolution visual interpretation are needed to establish external accuracy.",
        f"- Landsat 5 (2005, 2010) has coarser signal-to-noise than Landsat 8/9 (2015–2025).",
        f"- Cloud masking in the dry season (Jan–Apr) reduces but does not eliminate cloud effects.",
        f"- SVM scaling parameters are saved per-year and are not transferable across years.",
        f"- Held-out test support for water and agriculture/barren is low or absent in some years (0–2 sites per class/year), so class-specific accuracy estimates are unstable or unavailable.",
        f"- Class code 3 combines active cropland and bare soil; these may be separable in a",
        f"  higher-resolution study but are merged here to meet sample support targets.",
        f"",
        f"## Output files",
        f"",
        f"| File | Description |",
        f"|---|---|",
        f"| `labels/labels.csv` | Reviewed and validated reference labels |",
        f"| `labels/split.csv` | Block-level train/test split (seed=42) |",
        f"| `results/lulc/metrics.csv` | OA, kappa, PA, UA per model/year/class |",
        f"| `results/lulc/confusion_<model>_<year>.csv` | Confusion matrices |",
        f"| `results/lulc/model_settings.json` | Hyperparameters used |",
        f"| `results/lulc/model_selection.txt` | Winning family and rationale |",
        f"| `manifests/parth.csv` | Delivery manifest with asset/file URIs |",
        f"| `gee/lulc/compare.js` | Earth Engine classifier script |",
        f"| `gee/lulc/compare.py` | Python pipeline (fixture + local) |",
        f"",
        f"## Handoff",
        f"",
        f"- **Pulkit**: receive `lulc_YYYY.tif` from `manifests/parth.csv`. Overlay 2020 on Dayal's grid.",
        f"  Verify all valid codes are in {{1,2,3,4}} (nodata=0).",
        f"- **Navya**: join `lulc_YYYY.tif` with `env_YYYY.tif` for class-temperature summaries.",
        f"- **Dayal**: supply `stack_YYYY.tif` and confirm grid_id and affine transform before full run.",
        f"",
        f"## Run commands (reproducibility)",
        f"",
        f"```bash",
        f"# Environment",
        f"python --version        # Python 3.12.10",
        f"pip install -r requirements.txt",
        f"",
        f"# Phase 1: validate labels and assign split",
        f"python gee/lulc/prepare_labels.py --fixture    # fixture test",
        f"python gee/lulc/prepare_labels.py              # real data",
        f"",
        f"# Phase 2: pilot comparison",
        f"python gee/lulc/compare.py --year 2020 --fixture",
        f"python gee/lulc/compare.py --year 2020 --stack-dir GIS_DATA_DIR/final/v1",
        f"",
        f"# Phase 3: full five-year run",
        f"python gee/lulc/compare.py --all-years --stack-dir GIS_DATA_DIR/final/v1 --export",
        f"",
        f"# Error analysis and report",
        f"python gee/lulc/error_analysis.py",
        f"```",
        f"",
        f"{'> **NOTE:** All results in this section are from SYNTHETIC FIXTURE data.' if fixture else ''}",
        f"",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()

    print(f"[INFO] error_analysis.py | {datetime.now(timezone.utc).isoformat()}")

    metrics_df = load_metrics()
    selected_model = load_model_selection()
    print(f"[INFO] Selected model: {selected_model}")

    # Print summary to console
    print("\n=== Accuracy summary ===")
    pivot = metrics_df[metrics_df["model"] == selected_model].pivot_table(
        index=["year", "class_id"], values=["pa", "ua", "support", "oa", "kappa"],
        aggfunc="first"
    )
    print(pivot.to_string())

    # Confusion matrix summary
    print("\n=== Confusion matrix analysis ===")
    for yr in VALID_YEARS:
        cm_df = load_confusion(selected_model, yr)
        if cm_df is None:
            print(f"  Year {yr}: no confusion matrix found")
            continue
        print(f"\n  Year {yr} — {selected_model}:")
        print(cm_df.to_string())
        cm = cm_df.values
        if cm.shape[0] >= 3:
            bu_as_bare = cm[0, 2] if cm.shape[1] > 2 else 0
            bare_as_bu = cm[2, 0] if cm.shape[0] > 2 else 0
            if bu_as_bare + bare_as_bu > 0:
                print(f"  [FLAG] Built-up↔agriculture/barren misclassification: "
                      f"{bu_as_bare}+{bare_as_bu}")
        water_support = cm[3, :].sum() if cm.shape[0] >= 4 else 0
        if water_support < 5:
            print(f"  [FLAG] Water test support low: {water_support}")

    # Write report section
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_md = generate_report_section(metrics_df, selected_model, args.fixture)
    report_path = REPORT_DIR / "parth.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_md)
    print(f"\n[WRITTEN] {report_path}")
    print("[DONE] error_analysis.py complete.")


if __name__ == "__main__":
    main()
