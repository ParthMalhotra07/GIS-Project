# Results — LULC

Output files produced by `gee/lulc/compare.py` and `gee/lulc/error_analysis.py`.

| File | Description | Produced by |
|---|---|---|
| `metrics.csv` | OA, Kappa, PA, UA per model/year/class | `compare.py` |
| `confusion_<model>_<year>.csv` | Confusion matrix (rows=ref, cols=pred) | `compare.py` |
| `model_settings.json` | Hyperparameters | `compare.py` |
| `model_selection.txt` | Winning family + rationale | `compare.py` |
| `lulc_<year>_<model>.tif` | Classified raster (not in git) | `compare.js` / GEE export |

TIFF files are stored in the shared Drive/GEE asset folder. See `manifests/parth.csv` for exact URIs.
