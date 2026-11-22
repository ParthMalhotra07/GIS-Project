# GIS Elective — Electronic City–Anekal, Bengaluru

**Study area:** Electronic City–Anekal corridor, Bengaluru  
**Target years:** 2005 · 2010 · 2015 · 2020 · 2025  
**CRS:** WGS84 for labels; EPSG:32643 for analysis; 30 m grid  
**Due date:** _(confirm with team)_

## Team

| ID | Member | Workstream |
|---|---|---|
| BT2024167 | Dayal Gupta | Satellite imagery stacks, preprocessing, common grid |
| BT2024197 | Parth Malhotra | Land-cover classification, RF/SVM/CART comparison |
| BT2024237 | Navya Sharma | LST, NDVI, NDBI, NDWI, thermal analysis |
| BT2024060 | Pulkit Pandey | Change detection, Gi* hotspots, integration, final report |

## Repo layout

```
config/          Shared spatial contract (AOI, grid, classes)
gee/prep/        Dayal – imagery preprocessing scripts
gee/lulc/        Parth – label tools and classifier scripts
gee/thermal/     Navya – LST/index scripts
analysis/change/ Pulkit – transition and hotspot analysis
maps/            Pulkit – final map layouts
labels/          Parth – reference label CSVs and schema
results/lulc/    Parth – accuracy tables, model settings
manifests/       Per-producer delivery manifests
report/sections/ Per-author report markdown sections
tests/           Fixture data and unit tests (labelled synthetic)
```

## File contract (frozen)

| Producer | File | Bands / Codes |
|---|---|---|
| Dayal | `stack_YYYY.tif` | blue, green, red, nir, swir1, swir2, lst_k |
| Dayal | `qa_YYYY.tif` | n_opt, n_temp |
| **Parth** | **`lulc_YYYY.tif`** | **1=built-up, 2=vegetation, 3=agriculture/barren, 4=water; nodata=0; Byte** |
| Navya | `env_YYYY.tif` | lst_c, ndvi, ndbi, ndwi |

Continuous rasters: Float32, nodata -9999. Manifests record year, version, URI, CRS, grid_id, units, valid_fraction.

## Quick start

```bash
# 1. Clone
git clone https://github.com/ParthMalhotra07/GIS-Project.git
cd GIS-Project

# 2. Python environment (Python 3.12 tested)
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt

# 3. Run fixture tests (no cloud login needed)
python -m pytest tests/ -v

# 4. Prepare labels (after filling labels/sites.csv)
python gee/lulc/prepare_labels.py

# 5. Train pilot (requires stack_2020.tif from Dayal or fixture)
python gee/lulc/compare.py --year 2020 --fixture

# 6. Earth Engine classifier
# Open gee/lulc/compare.js in the GEE Code Editor
```

## Branch / PR order

```
chore/pulkit-bootstrap   → main   (Pulkit; unlocks all)
feat/dayal-grid          → main   (Dayal)
feat/parth-labels        → main   (Parth – Phase 1, this PR)
feat/parth-model-pilot   → main   (Parth – Phase 2)
feat/parth-lulc-release  → main   (Parth – Phase 3)
...
```

## Manifests

Each producer maintains `manifests/<owner>.csv`. Use `status=ready` only after reopening the actual export.

## Conventions

- Commit only owned files. Run `git status` and `git diff --staged` before committing.
- Large TIFFs go to the shared Drive/EE asset folder; commit code, small samples and manifests.
- Never invent asset IDs, accuracy scores or export success.
