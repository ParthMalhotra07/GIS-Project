"""Per-band-safe derivation of LST Celsius and Landsat spectral indices."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

NODATA = np.float32(-9999.0)
OUTPUT_BANDS = ("lst_c", "ndvi", "ndbi", "ndwi")
REQUIRED_INPUTS = ("lst_k", "red", "nir", "swir1", "green")


def derive_env(
    values: Mapping[str, np.ndarray],
    masks: Mapping[str, np.ndarray] | None = None,
    *,
    nodata: float = float(NODATA),
    denominator_epsilon: float = 0.0,
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Return output arrays and independent boolean validity masks.

    `denominator_epsilon=0` masks exact zero denominators. A positive epsilon
    can be supplied by an analysis that explicitly wants to reject near-zero
    sums. Negative reflectance and negative nonzero sums are retained.
    """
    missing = set(REQUIRED_INPUTS) - set(values)
    if missing:
        raise ValueError(f"missing input bands: {sorted(missing)}")
    if denominator_epsilon < 0:
        raise ValueError("denominator_epsilon must be nonnegative")

    arrays = {name: np.asarray(values[name], dtype=np.float64) for name in REQUIRED_INPUTS}
    shape = arrays["lst_k"].shape
    if any(a.shape != shape for a in arrays.values()):
        raise ValueError("all input bands must have the same shape")

    valid: dict[str, np.ndarray] = {}
    for name, array in arrays.items():
        band_valid = np.isfinite(array) & (array != nodata)
        if masks is not None and name in masks:
            supplied = np.asarray(masks[name], dtype=bool)
            if supplied.shape != shape:
                raise ValueError(f"mask shape mismatch for {name}")
            band_valid &= supplied
        valid[name] = band_valid

    results: dict[str, np.ndarray] = {}
    output_masks: dict[str, np.ndarray] = {}

    def store(name: str, data: np.ndarray, ok: np.ndarray) -> None:
        ok = ok & np.isfinite(data)
        output = np.full(shape, nodata, dtype=np.float32)
        output[ok] = data[ok].astype(np.float32)
        results[name] = output
        output_masks[name] = ok

    store("lst_c", arrays["lst_k"] - 273.15, valid["lst_k"])

    for name, upper, lower in (
        ("ndvi", "nir", "red"),
        ("ndbi", "swir1", "nir"),
        ("ndwi", "green", "nir"),
    ):
        denominator = arrays[upper] + arrays[lower]
        ok = valid[upper] & valid[lower] & (np.abs(denominator) > denominator_epsilon)
        data = np.zeros(shape, dtype=np.float64)
        np.divide(arrays[upper] - arrays[lower], denominator, out=data, where=ok)
        store(name, data, ok)

    return results, output_masks
