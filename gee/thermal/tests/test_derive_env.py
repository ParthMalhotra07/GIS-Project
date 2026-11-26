import numpy as np

from gee.thermal.derive_env import NODATA, derive_env


def test_hand_calculated_formulas_and_celsius():
    values = {
        "lst_k": np.array([[300.0]]),
        "red": np.array([[0.2]]),
        "nir": np.array([[0.6]]),
        "swir1": np.array([[0.3]]),
        "green": np.array([[0.3]]),
    }
    out, masks = derive_env(values)
    assert np.isclose(out["ndvi"][0, 0], 0.5)
    assert np.isclose(out["ndbi"][0, 0], -1 / 3)
    assert np.isclose(out["ndwi"][0, 0], -1 / 3)
    assert np.isclose(out["lst_c"][0, 0], 26.85, atol=1e-5)
    assert all(mask[0, 0] for mask in masks.values())


def test_zero_denominator_is_nodata_only_for_affected_indices():
    values = {
        "lst_k": np.array([[300.0]]),
        "red": np.array([[-0.2]]),
        "nir": np.array([[0.2]]),
        "swir1": np.array([[0.3]]),
        "green": np.array([[0.3]]),
    }
    out, masks = derive_env(values)
    assert not masks["ndvi"][0, 0]
    assert out["ndvi"][0, 0] == NODATA
    assert masks["lst_c"][0, 0]
    assert masks["ndbi"][0, 0]
    assert masks["ndwi"][0, 0]


def test_thermal_nodata_does_not_erase_valid_optical_indices():
    values = {
        "lst_k": np.array([[NODATA]]),
        "red": np.array([[0.2]]),
        "nir": np.array([[0.6]]),
        "swir1": np.array([[0.3]]),
        "green": np.array([[0.3]]),
    }
    out, masks = derive_env(values)
    assert not masks["lst_c"][0, 0]
    assert out["lst_c"][0, 0] == NODATA
    assert masks["ndvi"][0, 0] and np.isclose(out["ndvi"][0, 0], 0.5)
    assert masks["ndbi"][0, 0] and masks["ndwi"][0, 0]


def test_each_index_uses_only_its_required_pair_masks():
    values = {
        "lst_k": np.array([[300.0]]),
        "red": np.array([[0.2]]),
        "nir": np.array([[0.6]]),
        "swir1": np.array([[0.3]]),
        "green": np.array([[0.3]]),
    }
    masks = {"red": np.array([[False]]), "nir": np.array([[True]])}
    out, valid = derive_env(values, masks)
    assert valid["lst_c"][0, 0]
    assert not valid["ndvi"][0, 0]
    assert valid["ndbi"][0, 0] and valid["ndwi"][0, 0]
