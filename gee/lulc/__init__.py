"""
Shared utilities for the LULC pipeline.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VALID_YEARS = [2005, 2010, 2015, 2020, 2025]
VALID_CLASSES = [1, 2, 3, 4]
CLASS_NAMES = {1: "built-up", 2: "vegetation", 3: "agriculture/barren", 4: "water"}
BAND_NAMES = ["blue", "green", "red", "nir", "swir1", "swir2"]
SPLIT_SEED = 42
TRAIN_FRAC = 0.70
