# Land-Cover Classification — Methods, Results and Error Analysis

**Author:** Parth Malhotra (BT2024197)  
**Generated:** 2026-11-22  
**Data:** Real labels — see labels/labels.csv  
**Script:** `python gee/lulc/error_analysis.py`

## Study area and years

Electronic City–Anekal corridor, Bengaluru. Five target years: 2005, 2010, 2015, 2020, 2025.
CRS: WGS84 for labels; EPSG:32643 for analysis; 30 m grid (Landsat native resolution).

## Classes

| Code | Name | Description |
|---|---|---|
| 1 | built-up | Rooftops, roads, impervious surfaces |
| 2 | vegetation | Closed canopy trees, shrubs, grassland |
| 3 | agriculture/barren | Cropland (active or fallow), bare soil |
| 4 | water | Open water: lakes, ponds, canals |

## Reference label collection

Labels were collected using Google Earth Pro dated historical imagery and WorldCover 2020.
Each site has a stable `point_id`, spatial block, UTC/ISO image date, observer and confidence.
Sectors: NW (Parth), NE (Dayal), SW (Navya), SE (Pulkit).
Mixed pixels and uncertain sites were excluded (confidence < 2 not used for modelling).

## Spatial split

Whole spatial blocks (≥500 m) were assigned 70% train / 30% test with seed 42.
No block appears in both splits (zero overlap check is automated in `prepare_labels.py`).
The test split was frozen before any model was trained.

## Model comparison

Three families were compared on the same six reflectance predictors (blue, green, red, NIR, SWIR1, SWIR2):
Random Forest (100 trees), CART (min leaf 2), and RBF SVM (C=1).
For SVM, a StandardScaler was fit on training data inside each fold and applied unchanged to validation/test.
Model family was selected by mean training-fold OA across years; test scores were recorded once after selection.

**Selected family: CART**

## Overall accuracy by year

| Year | Model | OA | Kappa |
|---|---|---|---|
| 2005 | RF | 0.1250 | -0.0769 |
| 2005 | **CART** | 0.1250 | -0.0769 |
| 2005 | SVM | 0.2500 | 0.1111 |
| 2010 | RF | 0.3750 | 0.1667 |
| 2010 | **CART** | 0.0000 | -0.2800 |
| 2010 | SVM | 0.1250 | 0.0000 |
| 2015 | RF | 0.2500 | -0.0435 |
| 2015 | **CART** | 0.1250 | 0.0000 |
| 2015 | SVM | 0.2500 | 0.0769 |
| 2020 | RF | 0.2500 | 0.0400 |
| 2020 | **CART** | 0.0000 | -0.1852 |
| 2020 | SVM | 0.1250 | -0.0370 |
| 2025 | RF | 0.3750 | 0.1304 |
| 2025 | **CART** | 0.3750 | 0.2000 |
| 2025 | SVM | 0.2500 | 0.0769 |

## Per-class producer's (PA) and user's accuracy (UA) — CART

| Year | Class | PA | UA | Test Support |
|---|---|---|---|---|
| 2005 | 1 (built-up) | 1.0 | 1.0 | 1 ⚠ |
| 2005 | 2 (vegetation) | 0.0 | 0.0 | 1 ⚠ |
| 2005 | 3 (agriculture/barren) | 0.0 | 0.0 | 3 ⚠ |
| 2005 | 4 (water) | 0.0 | 0.0 | 3 ⚠ |
| 2010 | 1 (built-up) | 0.0 | 0.0 | 1 ⚠ |
| 2010 | 2 (vegetation) | 0.0 | 0.0 | 1 ⚠ |
| 2010 | 3 (agriculture/barren) | 0.0 | 0.0 | 3 ⚠ |
| 2010 | 4 (water) | 0.0 | nan | 3 ⚠ |
| 2015 | 1 (built-up) | 0.0 | 0.0 | 1 ⚠ |
| 2015 | 2 (vegetation) | 1.0 | 0.1667 | 1 ⚠ |
| 2015 | 3 (agriculture/barren) | 0.0 | nan | 3 ⚠ |
| 2015 | 4 (water) | 0.0 | nan | 3 ⚠ |
| 2020 | 1 (built-up) | 0.0 | 0.0 | 1 ⚠ |
| 2020 | 2 (vegetation) | 0.0 | 0.0 | 1 ⚠ |
| 2020 | 3 (agriculture/barren) | 0.0 | nan | 3 ⚠ |
| 2020 | 4 (water) | 0.0 | 0.0 | 3 ⚠ |
| 2025 | 1 (built-up) | 0.0 | 0.0 | 1 ⚠ |
| 2025 | 2 (vegetation) | 1.0 | 0.25 | 1 ⚠ |
| 2025 | 3 (agriculture/barren) | 0.6667 | 1.0 | 3 ⚠ |
| 2025 | 4 (water) | 0.0 | 0.0 | 3 ⚠ |

## Error analysis

### Known confusions

**Built-up ↔ agriculture/barren:** Bare rooftops and exposed soil share similar spectral
signatures in the SWIR bands. Sites near industrial zones and quarries are especially prone.
Mitigation: use independent visual checks in both classes; flag confidence=1 sites for review.

**Water — low support:** The Electronic City corridor has limited permanent water bodies.
Water pixels may be masked by cloud shadow. Report absent or weak class support explicitly.

**Vegetation ↔ agriculture:** Dense tree cover and irrigated cropland overlap in NIR.

### Support flags

- **Year 2005, class 1 (built-up)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2005, class 2 (vegetation)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2005, class 3 (agriculture/barren)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2005, class 4 (water)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2010, class 1 (built-up)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2010, class 2 (vegetation)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2010, class 3 (agriculture/barren)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2010, class 4 (water)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2015, class 1 (built-up)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2015, class 2 (vegetation)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2015, class 3 (agriculture/barren)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2015, class 4 (water)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2020, class 1 (built-up)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2020, class 2 (vegetation)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2020, class 3 (agriculture/barren)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2020, class 4 (water)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2025, class 1 (built-up)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2025, class 2 (vegetation)**: WEAK support (n=1) — accuracy estimate unreliable.
- **Year 2025, class 3 (agriculture/barren)**: WEAK support (n=3) — accuracy estimate unreliable.
- **Year 2025, class 4 (water)**: WEAK support (n=3) — accuracy estimate unreliable.

## Limitations

- Historical labels (2005, 2010) rely on Google Earth Pro historical imagery; temporal accuracy
  of reference dates is limited by available archive depth for the study area.
- Landsat 5 (2005, 2010) has coarser signal-to-noise than Landsat 8/9 (2015–2025).
- Cloud masking in the dry season (Jan–Apr) reduces but does not eliminate cloud effects.
- SVM scaling parameters are saved per-year and are not transferable across years.
- Class code 3 combines active cropland and bare soil; these may be separable in a
  higher-resolution study but are merged here to meet sample support targets.

## Output files

| File | Description |
|---|---|
| `labels/labels.csv` | Reviewed and validated reference labels |
| `labels/split.csv` | Block-level train/test split (seed=42) |
| `results/lulc/metrics.csv` | OA, kappa, PA, UA per model/year/class |
| `results/lulc/confusion_<model>_<year>.csv` | Confusion matrices |
| `results/lulc/model_settings.json` | Hyperparameters used |
| `results/lulc/model_selection.txt` | Winning family and rationale |
| `manifests/parth.csv` | Delivery manifest with asset/file URIs |
| `gee/lulc/compare.js` | Earth Engine classifier script |
| `gee/lulc/compare.py` | Python pipeline (fixture + local) |

## Handoff

- **Pulkit**: receive `lulc_YYYY.tif` from `manifests/parth.csv`. Overlay 2020 on Dayal's grid.
  Verify all valid codes are in {1,2,3,4} (nodata=0).
- **Navya**: join `lulc_YYYY.tif` with `env_YYYY.tif` for class-temperature summaries.
- **Dayal**: supply `stack_YYYY.tif` and confirm grid_id and affine transform before full run.

## Run commands (reproducibility)

```bash
# Environment
python --version        # Python 3.12.10
pip install -r requirements.txt

# Phase 1: validate labels and assign split
python gee/lulc/prepare_labels.py --fixture    # fixture test
python gee/lulc/prepare_labels.py              # real data

# Phase 2: pilot comparison
python gee/lulc/compare.py --year 2020 --fixture
python gee/lulc/compare.py --year 2020 --stack-dir GIS_DATA_DIR/final/v1

# Phase 3: full five-year run
python gee/lulc/compare.py --all-years --stack-dir GIS_DATA_DIR/final/v1 --export

# Error analysis and report
python gee/lulc/error_analysis.py
```


