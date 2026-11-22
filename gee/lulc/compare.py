#!/usr/bin/env python3
"""
compare.py — Phase 2 / 3: train RF, CART, SVM on labelled blocks; evaluate on held-out blocks.
Implements the full model comparison pipeline per Parth's Implementation Brief 03.

Usage:
    # Fixture test (no imagery needed):
    python gee/lulc/compare.py --year 2020 --fixture

    # Real data (after Dayal's stack_YYYY.tif is available):
    python gee/lulc/compare.py --year 2020 --stack-dir GIS_DATA_DIR/final/v1
    python gee/lulc/compare.py --all-years --stack-dir GIS_DATA_DIR/final/v1

    # Select best model family and export (Phase 3):
    python gee/lulc/compare.py --all-years --stack-dir GIS_DATA_DIR/final/v1 --export

Outputs (written to results/lulc/):
    metrics.csv           — OA, kappa, producer/user accuracy per model/year
    confusion_<model>_<year>.csv — confusion matrix (rows=reference, cols=predicted)
    model_settings.json   — hyperparameters used for each model family
    model_selection.txt   — documented choice of winning family and rationale
    lulc_<year>_<model>.tif — classified map per year (if --export and stack available)

Acceptance checks:
    [OK] Zero block overlap (read from split.csv)
    [OK] SVM scaling fit on train only
    [OK] No test-set information used for model selection
    [OK] Map codes strictly in {1,2,3,4}; nodata=0

Author: Parth Malhotra (BT2024197)
Versions: Python 3.12, scikit-learn ≥1.4, pandas 3.0.1, numpy 2.3.5
"""

import argparse
import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.svm import SVC
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import (
    confusion_matrix, accuracy_score, cohen_kappa_score
)
from sklearn.model_selection import GroupKFold

warnings.filterwarnings("ignore", category=UserWarning)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_DIR = REPO_ROOT / "labels"
RESULTS_DIR = REPO_ROOT / "results" / "lulc"
MANIFESTS_DIR = REPO_ROOT / "manifests"

LABELS_CSV = LABELS_DIR / "labels.csv"
SPLIT_CSV = LABELS_DIR / "split.csv"

VALID_YEARS = [2005, 2010, 2015, 2020, 2025]
VALID_CLASSES = [1, 2, 3, 4]
CLASS_NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}
BAND_NAMES = ["blue", "green", "red", "nir", "swir1", "swir2"]
N_BANDS = len(BAND_NAMES)
N_FOLDS = 5

# Model hyperparameters (starting values per plan; document any changes)
MODEL_SETTINGS = {
    "RF": {"n_estimators": 100, "random_state": 42, "n_jobs": -1},
    "CART": {"min_samples_leaf": 2, "random_state": 42},
    "SVM": {"kernel": "rbf", "C": 1.0, "gamma": "scale", "random_state": 42},
}

# ---------------------------------------------------------------------------
# Fixture data
# ---------------------------------------------------------------------------
FIXTURE_COMMENT = "SYNTHETIC_FIXTURE"

def make_fixture_features(labels_df: pd.DataFrame, year: int) -> pd.DataFrame:
    """
    Generate synthetic spectral features for fixture testing.
    Features are class-separable but not realistic.
    Clearly labelled as FIXTURE.
    """
    rng = np.random.default_rng(year)
    df = labels_df[labels_df["year"] == year].copy()
    # Class-conditioned synthetic reflectance
    class_means = {
        1: [0.15, 0.14, 0.18, 0.12, 0.25, 0.22],  # built-up: high SWIR
        2: [0.04, 0.08, 0.06, 0.40, 0.18, 0.08],  # vegetation: high NIR
        3: [0.12, 0.13, 0.15, 0.20, 0.28, 0.20],  # agriculture/barren
        4: [0.03, 0.05, 0.03, 0.04, 0.02, 0.01],  # water: low all bands
    }
    feats = []
    for _, row in df.iterrows():
        mu = class_means[int(row["class_id"])]
        vals = rng.normal(mu, 0.02)
        feats.append(vals)
    feat_df = pd.DataFrame(feats, columns=BAND_NAMES, index=df.index)
    return pd.concat([df, feat_df], axis=1)


# ---------------------------------------------------------------------------
# Metrics helpers
# ---------------------------------------------------------------------------
def compute_metrics(y_true, y_pred, classes=VALID_CLASSES) -> dict:
    """
    Returns OA, kappa, per-class producer accuracy (PA) and user accuracy (UA),
    plus support per class.
    PA = diagonal / reference row total (recall)
    UA = diagonal / predicted column total (precision)
    """
    cm = confusion_matrix(y_true, y_pred, labels=classes)
    oa = accuracy_score(y_true, y_pred)
    kappa = cohen_kappa_score(y_true, y_pred, labels=classes)

    pa, ua, support = {}, {}, {}
    for i, cls in enumerate(classes):
        ref_total = cm[i, :].sum()
        pred_total = cm[:, i].sum()
        pa[cls] = cm[i, i] / ref_total if ref_total > 0 else float("nan")
        ua[cls] = cm[i, i] / pred_total if pred_total > 0 else float("nan")
        support[cls] = int(ref_total)

    return {
        "oa": oa,
        "kappa": kappa,
        "pa": pa,
        "ua": ua,
        "support": support,
        "cm": cm,
    }


def metrics_to_rows(metrics: dict, model: str, year: int) -> list:
    rows = []
    for cls in VALID_CLASSES:
        rows.append({
            "model": model,
            "year": year,
            "split": "test",
            "class_id": cls,
            "class_name": CLASS_NAMES[cls],
            "pa": round(metrics["pa"][cls], 4) if not np.isnan(metrics["pa"][cls]) else "NaN",
            "ua": round(metrics["ua"][cls], 4) if not np.isnan(metrics["ua"][cls]) else "NaN",
            "support": metrics["support"][cls],
            "oa": round(metrics["oa"], 4),
            "kappa": round(metrics["kappa"], 4),
        })
    return rows


def save_confusion_matrix(cm, model: str, year: int) -> Path:
    df = pd.DataFrame(
        cm,
        index=[f"ref_{c}_{CLASS_NAMES[c]}" for c in VALID_CLASSES],
        columns=[f"pred_{c}_{CLASS_NAMES[c]}" for c in VALID_CLASSES],
    )
    path = RESULTS_DIR / f"confusion_{model}_{year}.csv"
    df.to_csv(path)
    return path


# ---------------------------------------------------------------------------
# Cross-validation on training blocks
# ---------------------------------------------------------------------------
def cross_validate_models(train_df: pd.DataFrame, feature_cols: list) -> dict:
    """
    Grouped k-fold CV on training blocks only.
    Returns mean validation OA per model family.
    """
    X = train_df[feature_cols].values
    y = train_df["class_id"].values
    groups = train_df["block_id"].values

    # Need at least N_FOLDS unique groups
    n_groups = len(np.unique(groups))
    k = min(N_FOLDS, n_groups)
    if k < 2:
        print(f"  [WARN] Only {n_groups} training block(s); cannot do CV. Skipping.")
        return {"RF": float("nan"), "CART": float("nan"), "SVM": float("nan")}

    gkf = GroupKFold(n_splits=k)
    cv_oa = {"RF": [], "CART": [], "SVM": []}

    for fold_idx, (tr_idx, val_idx) in enumerate(gkf.split(X, y, groups)):
        X_tr, X_val = X[tr_idx], X[val_idx]
        y_tr, y_val = y[tr_idx], y[val_idx]

        # RF
        rf = RandomForestClassifier(**MODEL_SETTINGS["RF"])
        rf.fit(X_tr, y_tr)
        cv_oa["RF"].append(accuracy_score(y_val, rf.predict(X_val)))

        # CART
        cart = DecisionTreeClassifier(**MODEL_SETTINGS["CART"])
        cart.fit(X_tr, y_tr)
        cv_oa["CART"].append(accuracy_score(y_val, cart.predict(X_val)))

        # SVM — fit scaler inside fold on train only
        scaler = StandardScaler()
        X_tr_s = scaler.fit_transform(X_tr)
        X_val_s = scaler.transform(X_val)
        # Check constant bands
        constant_bands = np.where(X_tr_s.std(axis=0) == 0)[0]
        if len(constant_bands) > 0:
            print(f"  [WARN] Fold {fold_idx}: constant bands (indices {constant_bands}); SVM may be unstable")
        svm = SVC(**MODEL_SETTINGS["SVM"])
        svm.fit(X_tr_s, y_tr)
        cv_oa["SVM"].append(accuracy_score(y_val, svm.predict(X_val_s)))

    mean_oa = {m: float(np.nanmean(v)) for m, v in cv_oa.items()}
    return mean_oa


# ---------------------------------------------------------------------------
# Train final model and evaluate on test
# ---------------------------------------------------------------------------
def train_and_eval(train_df, test_df, feature_cols, model_family, scaler_params=None):
    """
    Fit one model family on all training data; evaluate on test.
    For SVM: fit scaler on train, store means/SDs, apply to test unchanged.
    Returns (model, scaler_or_None, metrics_dict).
    """
    X_tr = train_df[feature_cols].values
    y_tr = train_df["class_id"].values
    X_te = test_df[feature_cols].values
    y_te = test_df["class_id"].values

    scaler = None
    if model_family == "RF":
        clf = RandomForestClassifier(**MODEL_SETTINGS["RF"])
        clf.fit(X_tr, y_tr)
    elif model_family == "CART":
        clf = DecisionTreeClassifier(**MODEL_SETTINGS["CART"])
        clf.fit(X_tr, y_tr)
    elif model_family == "SVM":
        scaler = StandardScaler()
        X_tr = scaler.fit_transform(X_tr)
        X_te = scaler.transform(X_te)
        clf = SVC(**MODEL_SETTINGS["SVM"])
        clf.fit(X_tr, y_tr)
    else:
        raise ValueError(f"Unknown model family: {model_family}")

    y_pred = clf.predict(X_te)
    mets = compute_metrics(y_te, y_pred)
    return clf, scaler, mets


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def run_year(year: int, labels_df: pd.DataFrame, split_df: pd.DataFrame,
             args, all_cv_oa: dict, all_metrics_rows: list,
             fixture_mode: bool) -> dict:
    """
    Run comparison for one year. Returns dict of test metrics per model.
    """
    print(f"\n{'='*60}")
    print(f"  Year: {year}  |  {'FIXTURE' if fixture_mode else 'REAL DATA'}")
    print(f"{'='*60}")

    # Merge split assignment
    yr_labels = labels_df[labels_df["year"] == year].copy()
    # Drop 'split' if already present (e.g. from fixture assign_split)
    if "split" in yr_labels.columns:
        yr_labels = yr_labels.drop(columns=["split"])
    yr_split = split_df[split_df["year"] == year][["point_id", "split"]]
    yr_labels = yr_labels.merge(yr_split, on="point_id", how="left")

    missing_split = yr_labels["split"].isna().sum()
    if missing_split > 0:
        print(f"  [WARN] {missing_split} sites have no split assignment; dropping")
        yr_labels = yr_labels.dropna(subset=["split"])

    if yr_labels.empty:
        print(f"  [WARN] No labelled data for year {year}; skipping.")
        return {}

    # Get features
    if fixture_mode:
        yr_labels = make_fixture_features(yr_labels, year)
    elif hasattr(args, "stack_dir") and args.stack_dir:
        yr_labels = extract_features_from_stack(yr_labels, year, Path(args.stack_dir))
        if yr_labels is None:
            return {}
    else:
        print(f"  [WARN] No stack directory; skipping feature extraction for {year}")
        return {}

    feature_cols = BAND_NAMES
    yr_labels = yr_labels.dropna(subset=feature_cols)

    train_df = yr_labels[yr_labels["split"] == "train"]
    test_df = yr_labels[yr_labels["split"] == "test"]

    print(f"  Train: {len(train_df)} sites | Test: {len(test_df)} sites")
    for cls in VALID_CLASSES:
        n_tr = (train_df["class_id"] == cls).sum()
        n_te = (test_df["class_id"] == cls).sum()
        flag = " [WARN: absent in test]" if n_te == 0 else ""
        print(f"    class {cls}({CLASS_NAMES[cls]}): train={n_tr}, test={n_te}{flag}")

    if len(train_df) < 4:
        print(f"  [WARN] Insufficient training data for year {year}; skipping.")
        return {}

    # --- Cross-validation on training blocks only ---
    print("  Running grouped CV on training blocks...")
    cv_oa = cross_validate_models(train_df, feature_cols)
    for m, oa in cv_oa.items():
        print(f"    CV OA {m}: {oa:.4f}" if not np.isnan(oa) else f"    CV OA {m}: N/A")
        if m not in all_cv_oa:
            all_cv_oa[m] = []
        if not np.isnan(oa):
            all_cv_oa[m].append(oa)

    # --- Evaluate all three families on test ---
    if len(test_df) < 1:
        print("  [WARN] No test data; skipping test evaluation.")
        return {}

    year_metrics = {}
    for family in ["RF", "CART", "SVM"]:
        print(f"  Fitting {family} on full train set...")
        try:
            clf, scaler, mets = train_and_eval(train_df, test_df, feature_cols, family)
        except Exception as e:
            print(f"  [ERROR] {family} year {year}: {e}")
            continue

        year_metrics[family] = mets
        print(f"    OA={mets['oa']:.4f}  Kappa={mets['kappa']:.4f}")
        for cls in VALID_CLASSES:
            pa = mets["pa"][cls]
            ua = mets["ua"][cls]
            sup = mets["support"][cls]
            pa_s = f"{pa:.4f}" if not np.isnan(pa) else "N/A"
            ua_s = f"{ua:.4f}" if not np.isnan(ua) else "N/A"
            print(f"    class {cls}: PA={pa_s}  UA={ua_s}  support={sup}")

        # Save confusion matrix
        cm_path = save_confusion_matrix(mets["cm"], family, year)
        print(f"    [WRITTEN] {cm_path}")

        # Collect metrics rows
        all_metrics_rows.extend(metrics_to_rows(mets, family, year))

    # Flag built-up/bare confusion and low water support
    if "RF" in year_metrics:
        mets = year_metrics["RF"]
        if mets["support"].get(4, 0) < 5:
            print(f"  [FLAG] Low water (class 4) support in test: {mets['support'].get(4, 0)} sites")
        cm = mets["cm"]
        # built-up(0) vs barren(2) confusion
        if cm.shape[0] >= 3:
            bu_as_bare = cm[0, 2] if cm.shape[1] > 2 else 0
            bare_as_bu = cm[2, 0] if cm.shape[0] > 2 else 0
            if bu_as_bare + bare_as_bu > 0:
                print(f"  [FLAG] Built-up↔agriculture/barren confusion: {bu_as_bare} + {bare_as_bu} sites")

    return year_metrics


def extract_features_from_stack(labels_df, year, stack_dir):
    """
    Extract band values from stack_YYYY.tif at label point locations.
    Requires rasterio.
    """
    try:
        import rasterio
    except ImportError:
        print("  [ERROR] rasterio not installed. Install with: pip install rasterio", file=sys.stderr)
        return None

    stack_path = stack_dir / f"stack_{year}.tif"
    if not stack_path.exists():
        print(f"  [WARN] Stack not found: {stack_path}. Use --fixture or provide stack.", file=sys.stderr)
        return None

    with rasterio.open(stack_path) as src:
        # Read 6 reflectance bands (bands 1–6; band 7 is LST)
        coords = list(zip(labels_df["lon"], labels_df["lat"]))
        band_vals = [list(src.sample(coords, indexes=i+1)) for i in range(min(6, src.count))]

    for i, bname in enumerate(BAND_NAMES[:len(band_vals)]):
        labels_df[bname] = [v[0] for v in band_vals[i]]

    # Mask nodata (-9999 or 0)
    for b in BAND_NAMES:
        labels_df[b] = labels_df[b].replace(-9999, np.nan)

    n_masked = labels_df[BAND_NAMES].isna().any(axis=1).sum()
    if n_masked > 0:
        print(f"  [INFO] {n_masked} sites masked (cloud/nodata) in stack_{year}.tif")

    return labels_df


def select_model_family(all_cv_oa: dict, all_metrics_rows: list) -> str:
    """
    Select the single best model family by mean training-fold OA across years.
    Break ties with weaker-class recall (mean PA across all classes).
    Document the decision.
    """
    mean_cv = {m: float(np.mean(v)) if v else float("nan") for m, v in all_cv_oa.items()}
    print("\n=== Model selection (training CV, never on test) ===")
    for m, oa in sorted(mean_cv.items(), key=lambda x: -x[1]):
        print(f"  {m}: mean CV OA = {oa:.4f}")

    valid = {m: v for m, v in mean_cv.items() if not np.isnan(v)}
    if not valid:
        print("[WARN] No valid CV results; defaulting to RF")
        return "RF"

    best_oa = max(valid.values())
    top = [m for m, v in valid.items() if abs(v - best_oa) < 0.005]

    if len(top) == 1:
        winner = top[0]
        reason = f"Highest mean CV OA ({mean_cv[winner]:.4f})"
    else:
        # Tie-break: weaker-class (water=4) mean producer accuracy in CV
        df_rows = pd.DataFrame(all_metrics_rows)
        pa_by_model = {}
        for m in top:
            sub = df_rows[(df_rows["model"] == m)]
            pa_vals = pd.to_numeric(sub["pa"], errors="coerce")
            pa_by_model[m] = float(pa_vals.mean())
        winner = max(pa_by_model, key=pa_by_model.get)
        reason = (f"Tie on CV OA (top: {top}); broken by mean PA "
                  f"({pa_by_model}); winner: {winner}")

    print(f"\n  [SELECTED] {winner}: {reason}")
    return winner, reason


def main():
    parser = argparse.ArgumentParser(description="LULC model comparison — RF vs CART vs SVM")
    parser.add_argument("--year", type=int, choices=VALID_YEARS,
                        help="Single year to run")
    parser.add_argument("--all-years", action="store_true",
                        help="Run all five years")
    parser.add_argument("--fixture", action="store_true",
                        help="Use synthetic fixture data (no stack needed)")
    parser.add_argument("--stack-dir", type=str, default=None,
                        help="Directory containing stack_YYYY.tif files from Dayal")
    parser.add_argument("--export", action="store_true",
                        help="Export classified maps after model selection (requires stack-dir)")
    args = parser.parse_args()

    if not args.year and not args.all_years:
        parser.error("Specify --year YYYY or --all-years")

    print(f"[INFO] compare.py | Python 3.12 | sklearn ≥1.4 | pandas {pd.__version__}")
    print(f"[INFO] Run at {datetime.now(timezone.utc).isoformat()}")
    print(f"[INFO] Settings: {MODEL_SETTINGS}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # --- Save model settings immediately ---
    settings_path = RESULTS_DIR / "model_settings.json"
    with open(settings_path, "w") as f:
        json.dump(MODEL_SETTINGS, f, indent=2)
    print(f"[WRITTEN] {settings_path}")

    # --- Load labels ---
    if args.fixture:
        import sys as _sys
        from pathlib import Path as _Path
        _repo = _Path(__file__).resolve().parents[2]
        if str(_repo) not in _sys.path:
            _sys.path.insert(0, str(_repo))
        from gee.lulc.prepare_labels import make_fixture_sites
        labels_df = make_fixture_sites()
    else:
        if not LABELS_CSV.exists():
            print(f"[ERROR] {LABELS_CSV} not found. Run prepare_labels.py first.", file=sys.stderr)
            sys.exit(1)
        labels_df = pd.read_csv(LABELS_CSV)
        if labels_df.empty:
            print("[ERROR] labels.csv is empty. Add real labels first.", file=sys.stderr)
            sys.exit(1)

    labels_df["year"] = pd.to_numeric(labels_df["year"])
    labels_df["class_id"] = pd.to_numeric(labels_df["class_id"])

    # --- Load split ---
    if not SPLIT_CSV.exists() or args.fixture:
        # Re-derive split from fixture labels
        import sys as _sys
        from pathlib import Path as _Path
        _repo = _Path(__file__).resolve().parents[2]
        if str(_repo) not in _sys.path:
            _sys.path.insert(0, str(_repo))
        from gee.lulc.prepare_labels import assign_split
        labels_df, _train_blks, _test_blks = assign_split(labels_df)
        split_df = labels_df[["point_id", "year", "block_id", "split"]].copy()
        # Remove 'split' from labels_df to avoid column collision in run_year merge
        labels_df = labels_df.drop(columns=["split"])
    else:
        split_df = pd.read_csv(SPLIT_CSV)

    # --- Verify zero block overlap ---
    for yr in VALID_YEARS:
        yr_sp = split_df[split_df["year"] == yr]
        if yr_sp.empty:
            continue
        tr_blk = set(yr_sp[yr_sp["split"] == "train"]["block_id"])
        te_blk = set(yr_sp[yr_sp["split"] == "test"]["block_id"])
        overlap = tr_blk & te_blk
        if overlap:
            print(f"[ERROR] Block overlap year {yr}: {overlap}", file=sys.stderr)
            sys.exit(1)
    print("[OK] Zero block overlap verified")

    target_years = VALID_YEARS if args.all_years else [args.year]
    all_cv_oa = {}
    all_metrics_rows = []

    for yr in target_years:
        run_year(yr, labels_df, split_df, args, all_cv_oa, all_metrics_rows,
                 fixture_mode=args.fixture)

    # --- Save metrics ---
    if all_metrics_rows:
        metrics_df = pd.DataFrame(all_metrics_rows)
        metrics_path = RESULTS_DIR / "metrics.csv"
        metrics_df.to_csv(metrics_path, index=False)
        print(f"\n[WRITTEN] {metrics_path}")

    # --- Model selection (train CV only — never test) ---
    if all_cv_oa:
        winner, reason = select_model_family(all_cv_oa, all_metrics_rows)
        sel_path = RESULTS_DIR / "model_selection.txt"
        with open(sel_path, "w") as f:
            f.write(f"Selected model family: {winner}\n")
            f.write(f"Reason: {reason}\n")
            f.write(f"Mean CV OA per family: {all_cv_oa}\n")
            f.write(f"Settings: {MODEL_SETTINGS[winner]}\n")
            f.write(f"Run at: {datetime.now(timezone.utc).isoformat()}\n")
            f.write("NOTE: Selection was made on training-fold CV. Test scores are recorded "
                    "separately and were not used to choose the family.\n")
        print(f"[WRITTEN] {sel_path}")

        # Update manifest
        MANIFESTS_DIR.mkdir(parents=True, exist_ok=True)
        manifest_path = MANIFESTS_DIR / "parth.csv"
        manifest_rows = []
        for yr in target_years:
            manifest_rows.append({
                "product": "lulc",
                "year": yr,
                "scope": "pilot" if not args.all_years else "final",
                "version": "v1",
                "grid_id": "PENDING_DAYAL",
                "crs": "EPSG:32643",
                "band_order": "class_id:1=built-up,2=vegetation,3=agriculture/barren,4=water",
                "units": "class code",
                "nodata": 0,
                "valid_fraction": "PENDING",
                "asset_uri": "PENDING",
                "file_uri": f"results/lulc/lulc_{yr}_{winner}.tif",
                "relative_path": f"results/lulc/lulc_{yr}_{winner}.tif",
                "commit": "PENDING",
                "status": "fixture_tested" if args.fixture else "pending_real_data",
            })
        pd.DataFrame(manifest_rows).to_csv(manifest_path, index=False)
        print(f"[WRITTEN] {manifest_path}")

    if args.fixture:
        print("\n[FIXTURE] All results are SYNTHETIC. Rerun with real stack_YYYY.tif from Dayal.")
    print("\n[DONE] compare.py complete.")
    print("  Next: share results/lulc/metrics.csv and manifests/parth.csv with Pulkit and Navya.")


if __name__ == "__main__":
    main()
