import numpy as np
import pandas as pd

from heatrisk.forecast import FIELDS, evaluate, examples


def test_cohort_excludes_untested_history_and_keeps_unknown_outcome():
    frame = pd.DataFrame({f"{field}_{y}": [1., 2., 3.] for field in FIELDS for y in (2015, 2020)})
    for year in (2015, 2020, 2025):
        frame[f"gi_z_{year}"] = [1., 1., 1.]
        frame[f"hot_{year}"] = 0
    frame.loc[0, "gi_z_2015"] = np.nan
    frame.loc[1, "gi_z_2025"] = np.nan
    output = examples(frame, 2020)
    assert list(output.index) == [1, 2]
    assert pd.isna(output.loc[1, "label"])
    assert output.loc[2, "label"] == 0


def test_fixed_budget_is_frozen_before_excluding_unknown_outcomes():
    ids = np.array([f"c{i:03}" for i in range(101)])
    scores = np.ones(101)
    labels = np.zeros(101)
    labels[[0, 100]] = 1
    labels[1] = np.nan
    metrics = evaluate(ids, scores, labels)
    assert metrics["hits"] == metrics["unknown_top"] == 1
    assert metrics["precision"] == 1/99
    assert metrics["recall"] == .5
