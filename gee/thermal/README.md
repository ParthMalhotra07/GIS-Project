# Navya thermal workflow

The derivation helpers consume already-scaled Dayal bands: reflectance is
`DN*0.0000275 - 0.2`, LST is kelvin, and indices are computed with explicit
arithmetic. Output order is `lst_c,ndvi,ndbi,ndwi`. Exact zero denominators are
masked; negative reflectance and nonzero negative sums are retained. Thermal,
NDVI, NDBI and NDWI masks remain independent.

## Inputs and grid

The current Dayal manifest has no full-grid stacks. It has 400×500 v2 pilot
stacks for 2015 and 2020. Both stacks were reopened and used for sample
formula checks (`results/thermal/dayal_pilot_checks.json`). Full-grid
environment exports therefore composite Landsat Collection 2 Level 2 over
January 1 through May 1 (January–April) and apply the grid from
`config/grid.json`: EPSG:32643, 1100×1120, transform
`[30,0,776640,0,-30,1433340]`. No grid is inferred from scale alone.

For Landsat 5 (2005/2010), optical bands are SR_B1,2,3,4,5,7 and ST_B6. For
Landsat 8 (2015/2020), use SR_B2,3,4,5,6,7 and ST_B10; for Landsat 9 (2025),
the same OLI/thermal mapping applies. Optical scaling is
`DN*0.0000275 - 0.2`; temperature scaling is `DN*0.00341802 + 149.0`. QA_PIXEL
fill, dilated cloud, cirrus, cloud, shadow and snow bits plus QA_RADSAT are
masked. Optical and thermal observation counts are summarized independently.

## Pilot and annual runs

The first 2020 full-grid output is kept in the `pilot/v2` namespace; the initial
`pilot/v1` attempt was preserved and failed reopening because its origin and
dimensions were expanded by one pixel. The v2 polygon is inset 1 m and the
extent carrier is explicitly reprojected to the contract transform. The
Earth Engine asset keeps independent band masks. Drive GeoTIFF export uses
`formatOptions.noData=-9999`.

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python gee/thermal/export_env.py --year 2020 --version pilot2 --submit
python gee/thermal/export_env.py --year 2020 --version pilot2 --monitor --verify
python gee/thermal/export_env.py --years all --version final --submit
python gee/thermal/export_env.py --years all --version final --monitor --verify
python gee/thermal/stats.py --fixture
python gee/thermal/stats.py --real
```

Tasks and exact IDs are retained in `results/thermal/tasks.json`; reopened
metadata and per-band coverage/quantiles are written to
`results/thermal/validation_<version>.json`. Drive output is written to
`GIS_ENV`; assets are under
`projects/gis-landcover-bengaluru-515517/assets/thermal/final/v1/`.

`stats.py` uses deterministic 300 m cells aligned to 10×10 source pixels when
`cells.gpkg` is unavailable. Regression eligibility uses the joint four-band
mask and in-AOI pixel-center denominator. Class temperature summaries use a
separate denominator for each class and year. Results describe clear-sky
daytime surface temperature and index associations, not causal effects.

Install the workstream dependencies with
`python -m pip install -r gee/thermal/requirements.txt`. Fixture mode writes
synthetic CSVs and plots only under `results/thermal/fixture/`; it is kept
separate from the real annual outputs.
