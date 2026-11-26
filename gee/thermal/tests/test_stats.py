import numpy as np
import pandas as pd

from gee.thermal.derive_env import NODATA, OUTPUT_BANDS
from gee.thermal.stats import aggregate_cells, class_temperature_stats, fit_relationships


def test_cell_retention_uses_joint_valid_in_aoi_denominator_at_exact_half():
    shape = (10, 10)
    env = {name: np.ones(shape, dtype=float) for name in OUTPUT_BANDS}
    eligible = np.ones(shape, dtype=bool)
    for name in OUTPUT_BANDS:
        env[name].flat[50:] = NODATA
    result = aggregate_cells(env, eligible)
    assert len(result) == 1
    assert result.loc[0, "eligible_pixels"] == 100
    assert result.loc[0, "joint_valid_pixels"] == 50
    assert result.loc[0, "retained"]


def test_cells_below_half_or_without_eligible_pixels_are_excluded():
    shape = (20, 10)
    env = {name: np.ones(shape, dtype=float) for name in OUTPUT_BANDS}
    eligible = np.zeros(shape, dtype=bool)
    eligible[:10] = True
    for name in OUTPUT_BANDS:
        env[name][:10, :5] = NODATA
    result = aggregate_cells(env, eligible)
    assert result.loc[0, "valid_fraction"] == 0.5
    assert result.loc[0, "retained"]
    assert not result.loc[1, "retained"]
    assert result.loc[1, "eligible_pixels"] == 0


def test_class_temperature_uses_each_classes_own_valid_denominator():
    lst = np.array([[30, 32, 20, 22, NODATA, 10, 12, 14]], dtype=float)
    lulc = np.array([[1, 1, 2, 2, 2, 3, 4, 0]])
    classes, contrast = class_temperature_stats(lst, lulc)
    built = classes.set_index("class_id").loc[1]
    vegetation = classes.set_index("class_id").loc[2]
    assert built["n_valid"] == 2
    assert vegetation["n_valid"] == 2
    assert np.isclose(built["mean_c"], 31)
    assert np.isclose(vegetation["mean_c"], 21)
    assert np.isclose(contrast.loc[0, "built_up_minus_vegetation_c"], 10)
    assert np.isclose(built["area_km2"], 2 * 900 / 1_000_000)


def test_empty_class_reports_missing_statistics():
    lst = np.array([[30.0, 31.0]])
    lulc = np.array([[1, 1]])
    classes, contrast = class_temperature_stats(lst, lulc)
    water = classes.set_index("class_id").loc[4]
    assert water["n_valid"] == 0
    assert np.isnan(water["mean_c"])
    assert np.isnan(contrast.loc[0, "built_up_minus_vegetation_c"])


def test_regression_reports_expected_sample_size_and_coefficients():
    rows = []
    for row in range(4):
        for col in range(4):
            ndvi = (row + col) / 10
            ndbi = (row - col) / 20
            ndwi = (col - row) / 30
            lst = 25 + 4 * ndvi + 2 * ndbi - ndwi
            rows.append({
                "row": row, "col": col, "retained": True,
                "lst_c_mean": lst, "ndvi_mean": ndvi, "ndbi_mean": ndbi, "ndwi_mean": ndwi,
            })
    diagnostics, corr, predictor_corr, residual = fit_relationships(pd.DataFrame(rows))
    assert diagnostics["n_cells"] == 16
    assert diagnostics["r2"] > 0.999999
    assert np.isclose(diagnostics["coefficients"]["ndvi"], 4)
    assert len(corr) == 3
    assert predictor_corr.shape == (3, 3)
    assert np.max(np.abs(residual)) < 1e-9
