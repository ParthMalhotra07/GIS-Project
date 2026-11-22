"""
tests/test_compare.py — unit tests for compare.py (Python pipeline)

All tests use fixture data only. Labelled SYNTHETIC_FIXTURE.

Run:
    python -m pytest tests/test_compare.py -v
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from gee.lulc.compare import (
    compute_metrics,
    make_fixture_features,
    cross_validate_models,
    train_and_eval,
    BAND_NAMES,
    VALID_CLASSES,
)
from gee.lulc.prepare_labels import make_fixture_sites, validate, assign_split


@pytest.fixture
def fixture_data():
    df = make_fixture_sites()
    flags = []
    df = validate(df, flags)
    df, _, _ = assign_split(df)
    return df


@pytest.fixture
def fixture_year_2020(fixture_data):
    yr_df = make_fixture_features(fixture_data, 2020)
    return yr_df


# ============================================================
# 1. Metrics computation
# ============================================================
class TestMetrics:
    def test_perfect_prediction(self):
        y = [1, 2, 3, 4, 1, 2, 3, 4]
        mets = compute_metrics(y, y)
        assert abs(mets["oa"] - 1.0) < 1e-6
        assert abs(mets["kappa"] - 1.0) < 1e-6

    def test_oa_in_valid_range(self):
        y_true = [1, 2, 3, 4, 1, 2]
        y_pred = [1, 2, 3, 1, 2, 2]
        mets = compute_metrics(y_true, y_pred)
        assert 0.0 <= mets["oa"] <= 1.0
        assert -1.0 <= mets["kappa"] <= 1.0

    def test_pa_ua_formula(self):
        # Manual: 2×2 for classes 1 and 2 only
        y_true = [1, 1, 1, 2, 2, 2]
        y_pred = [1, 1, 2, 2, 2, 1]
        mets = compute_metrics(y_true, y_pred, classes=[1, 2, 3, 4])
        # class 1: ref_total=3, correct=2 → PA=2/3
        assert abs(mets["pa"][1] - 2/3) < 1e-6
        # class 1: pred_total=3, correct=2 → UA=2/3
        assert abs(mets["ua"][1] - 2/3) < 1e-6

    def test_zero_support_class_is_nan(self):
        y_true = [1, 2, 1, 2]
        y_pred = [1, 2, 1, 2]
        mets = compute_metrics(y_true, y_pred)
        # class 3 and 4 have no reference samples
        assert np.isnan(mets["pa"][3])
        assert np.isnan(mets["pa"][4])

    def test_confusion_matrix_shape(self):
        y = [1, 2, 3, 4]
        mets = compute_metrics(y, y)
        assert mets["cm"].shape == (4, 4)


# ============================================================
# 2. Fixture feature generation
# ============================================================
class TestFixtureFeatures:
    def test_all_bands_present(self, fixture_year_2020):
        for b in BAND_NAMES:
            assert b in fixture_year_2020.columns

    def test_no_all_nan_rows(self, fixture_year_2020):
        nan_rows = fixture_year_2020[BAND_NAMES].isna().all(axis=1).sum()
        assert nan_rows == 0

    def test_classes_separable(self, fixture_year_2020):
        """Water should have lower NIR mean than vegetation."""
        veg = fixture_year_2020[fixture_year_2020["class_id"] == 2]["nir"].mean()
        water = fixture_year_2020[fixture_year_2020["class_id"] == 4]["nir"].mean()
        assert veg > water, "Fixture NIR: vegetation should exceed water"


# ============================================================
# 3. Model training and evaluation
# ============================================================
class TestModelTraining:
    def test_rf_trains_without_error(self, fixture_year_2020):
        train = fixture_year_2020[fixture_year_2020["split"] == "train"]
        test  = fixture_year_2020[fixture_year_2020["split"] == "test"]
        if train.empty or test.empty:
            pytest.skip("No train/test data in fixture")
        clf, scaler, mets = train_and_eval(train, test, BAND_NAMES, "RF")
        assert 0.0 <= mets["oa"] <= 1.0
        assert scaler is None  # RF doesn't use scaler

    def test_svm_scaler_not_none(self, fixture_year_2020):
        train = fixture_year_2020[fixture_year_2020["split"] == "train"]
        test  = fixture_year_2020[fixture_year_2020["split"] == "test"]
        if train.empty or test.empty:
            pytest.skip("No train/test data in fixture")
        clf, scaler, mets = train_and_eval(train, test, BAND_NAMES, "SVM")
        assert scaler is not None, "SVM must return a fitted scaler"
        assert 0.0 <= mets["oa"] <= 1.0

    def test_cart_trains_without_error(self, fixture_year_2020):
        train = fixture_year_2020[fixture_year_2020["split"] == "train"]
        test  = fixture_year_2020[fixture_year_2020["split"] == "test"]
        if train.empty or test.empty:
            pytest.skip("No train/test data in fixture")
        clf, scaler, mets = train_and_eval(train, test, BAND_NAMES, "CART")
        assert 0.0 <= mets["oa"] <= 1.0

    def test_map_codes_valid(self, fixture_year_2020):
        """Predictions must only be from {1,2,3,4}."""
        train = fixture_year_2020[fixture_year_2020["split"] == "train"]
        test  = fixture_year_2020[fixture_year_2020["split"] == "test"]
        if train.empty or test.empty:
            pytest.skip("No train/test data in fixture")
        from sklearn.ensemble import RandomForestClassifier
        clf = RandomForestClassifier(n_estimators=10, random_state=42)
        clf.fit(train[BAND_NAMES].values, train["class_id"].values)
        preds = set(clf.predict(test[BAND_NAMES].values).tolist())
        assert preds.issubset({1, 2, 3, 4}), f"Invalid predictions: {preds - {1,2,3,4}}"

    def test_fixture_rf_oa_above_chance(self, fixture_year_2020):
        """Fixture is designed to be separable; RF should beat random (25%)."""
        train = fixture_year_2020[fixture_year_2020["split"] == "train"]
        test  = fixture_year_2020[fixture_year_2020["split"] == "test"]
        if train.empty or test.empty:
            pytest.skip("No train/test data in fixture")
        clf, _, mets = train_and_eval(train, test, BAND_NAMES, "RF")
        assert mets["oa"] > 0.5, f"RF OA {mets['oa']:.3f} suspiciously low on separable fixture"


# ============================================================
# 4. Cross-validation
# ============================================================
class TestCrossValidation:
    def test_cv_returns_all_models(self, fixture_year_2020):
        train = fixture_year_2020[fixture_year_2020["split"] == "train"]
        if len(train) < 4:
            pytest.skip("Insufficient training data")
        cv_oa = cross_validate_models(train, BAND_NAMES)
        for m in ["RF", "CART", "SVM"]:
            assert m in cv_oa, f"Missing CV result for {m}"

    def test_cv_oa_in_valid_range(self, fixture_year_2020):
        train = fixture_year_2020[fixture_year_2020["split"] == "train"]
        if len(train) < 4:
            pytest.skip("Insufficient training data")
        cv_oa = cross_validate_models(train, BAND_NAMES)
        for m, oa in cv_oa.items():
            if not np.isnan(oa):
                assert 0.0 <= oa <= 1.0, f"{m} CV OA {oa} out of [0,1]"
