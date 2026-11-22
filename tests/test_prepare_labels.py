"""
tests/test_prepare_labels.py — unit tests for prepare_labels.py

All tests use synthetic fixture data only. No internet, no GEE, no real imagery.
Labelled SYNTHETIC_FIXTURE.

Run:
    python -m pytest tests/ -v
    python -m pytest tests/test_prepare_labels.py -v
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

# Add repo root to path
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from gee.lulc.prepare_labels import (
    make_fixture_sites,
    validate,
    assign_split,
    VALID_YEARS,
    VALID_CLASSES,
    SPLIT_SEED,
    TRAIN_FRAC,
)


# ============================================================
# Fixtures
# ============================================================
@pytest.fixture
def fixture_df():
    return make_fixture_sites()


# ============================================================
# 1. Fixture structure
# ============================================================
class TestFixtureStructure:
    def test_all_classes_present(self, fixture_df):
        for cls in VALID_CLASSES:
            assert cls in fixture_df["class_id"].values, f"Class {cls} missing from fixture"

    def test_all_years_present(self, fixture_df):
        for yr in VALID_YEARS:
            assert yr in fixture_df["year"].values, f"Year {yr} missing from fixture"

    def test_no_missing_required_columns(self, fixture_df):
        required = ["point_id","lon","lat","year","class_id","source",
                    "ref_date","block_id","sector","observer","confidence"]
        for col in required:
            assert col in fixture_df.columns, f"Column {col} missing"

    def test_all_point_ids_unique_within_year(self, fixture_df):
        dups = fixture_df.duplicated(subset=["point_id", "year"])
        assert not dups.any(), "Duplicate (point_id, year) rows found in fixture"

    def test_coords_within_aoi(self, fixture_df):
        assert fixture_df["lon"].between(77.55, 77.90).all(), "Longitude out of AOI bounds"
        assert fixture_df["lat"].between(12.65, 12.95).all(), "Latitude out of AOI bounds"


# ============================================================
# 2. Validation logic
# ============================================================
class TestValidation:
    def test_valid_fixture_passes_cleanly(self, fixture_df):
        flags = []
        result = validate(fixture_df.copy(), flags)
        # Only low-confidence flags expected (fixture uses confidence=3, so none)
        structural_flags = [f for f in flags if f["flag"] not in ("low_confidence",)]
        assert len(structural_flags) == 0, f"Unexpected structural flags: {structural_flags}"

    def test_invalid_class_flagged(self, fixture_df):
        bad = fixture_df.copy()
        bad.loc[bad.index[0], "class_id"] = 99
        flags = []
        result = validate(bad, flags)
        flag_types = [f["flag"] for f in flags]
        assert "invalid_class_id" in flag_types

    def test_invalid_year_flagged(self, fixture_df):
        bad = fixture_df.copy()
        bad.loc[bad.index[0], "year"] = 2022
        flags = []
        validate(bad, flags)
        assert any(f["flag"] == "invalid_year" for f in flags)

    def test_missing_date_flagged(self, fixture_df):
        bad = fixture_df.copy()
        bad.loc[bad.index[0], "ref_date"] = ""
        flags = []
        validate(bad, flags)
        assert any(f["flag"] == "missing_date" for f in flags)

    def test_duplicate_flagged(self, fixture_df):
        dup = pd.concat([fixture_df, fixture_df.iloc[:2]], ignore_index=True)
        flags = []
        validate(dup, flags)
        assert any(f["flag"] == "duplicate" for f in flags)

    def test_low_confidence_flagged(self, fixture_df):
        bad = fixture_df.copy()
        bad.loc[bad.index[0], "confidence"] = 1
        flags = []
        validate(bad, flags)
        assert any(f["flag"] == "low_confidence" for f in flags)


# ============================================================
# 3. Split logic
# ============================================================
class TestSplit:
    def test_zero_block_overlap(self, fixture_df):
        flags = []
        df = validate(fixture_df.copy(), flags)
        df_split, train_blks, test_blks = assign_split(df)
        assert len(train_blks & test_blks) == 0, f"Block overlap: {train_blks & test_blks}"

    def test_split_ratio_approximate(self, fixture_df):
        flags = []
        df = validate(fixture_df.copy(), flags)
        df_split, train_blks, test_blks = assign_split(df)
        total = len(train_blks) + len(test_blks)
        actual_train_frac = len(train_blks) / total
        # Allow ±15% tolerance (small fixture has few blocks)
        assert abs(actual_train_frac - TRAIN_FRAC) < 0.15, \
            f"Train fraction {actual_train_frac:.2f} far from {TRAIN_FRAC}"

    def test_split_deterministic(self, fixture_df):
        flags1, flags2 = [], []
        df1 = validate(fixture_df.copy(), flags1)
        df2 = validate(fixture_df.copy(), flags2)
        df1, trn1, tst1 = assign_split(df1)
        df2, trn2, tst2 = assign_split(df2)
        assert trn1 == trn2, "Split is not deterministic (seed broken)"
        assert tst1 == tst2

    def test_all_rows_have_split(self, fixture_df):
        flags = []
        df = validate(fixture_df.copy(), flags)
        df_split, _, _ = assign_split(df)
        assert df_split["split"].isin(["train", "test"]).all()

    def test_same_block_always_same_split(self, fixture_df):
        flags = []
        df = validate(fixture_df.copy(), flags)
        df_split, _, _ = assign_split(df)
        for blk, grp in df_split.groupby("block_id"):
            splits = grp["split"].unique()
            assert len(splits) == 1, f"Block {blk} has mixed splits: {splits}"
