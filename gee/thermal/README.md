# Navya thermal derivations

`derive_env.js` derives Earth Engine images from Dayal stacks whose optical
bands are already scaled reflectance and whose `lst_k` band is already kelvin.
It returns `lst_c,ndvi,ndbi,ndwi` in that order and does not apply DN scaling.

`derive_env.py` is the NumPy equivalent used for offline fixture checks. It
returns `(values, masks)`: each band's boolean mask remains independent, so a
missing thermal value does not erase optical indices and vice versa. Invalid
array positions are filled with `-9999` in the returned values. Earth Engine
exports should keep masks on the image and use GeoTIFF `noData=-9999` so masks
are materialized as nodata during export without making sentinels valid pixels.

Formulas:

- `lst_c = lst_k - 273.15`
- `ndvi = (nir - red) / (nir + red)`
- `ndbi = (swir1 - nir) / (swir1 + nir)`
- `ndwi = (green - nir) / (green + nir)`

Exact zero denominators are nodata. The Python helper also accepts an explicit
`denominator_epsilon` for analyses that choose to reject near-zero sums; its
default is zero. Negative reflectance and negative nonzero sums are retained.
Inspect denominator distributions and index outliers before summarizing.

Run the offline tests from the repository root:

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python -m pytest gee/thermal/tests -v
node --check gee/thermal/derive_env.js
```

Dependencies are NumPy and pytest from the repository's root
`requirements.txt`; the JavaScript helper runs in Earth Engine Code Editor or
with the Earth Engine JavaScript API available.
