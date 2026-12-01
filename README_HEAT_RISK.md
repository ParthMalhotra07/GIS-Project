# Heat-risk extension: what was added and why

Branch: `navya/heat-risk-extension` (based on `main` at 20ffdb4) · Author: Navya Sharma, with AI assistance

## Why

The professor did not want a plain land-use/land-cover (LULC) project, and our own LULC v8
maps are not reliable enough to build on (agriculture/barren is mapped at 0 for 2005–2020,
built-up swings from 86% to 8%; see `docs/acceptance/`). So this branch changes the question
from *"how did land cover change?"* to:

> **Where is surface heat building up, who is exposed to it, did the new metro make it worse,
> and where would cooling help most?**

It adds three new dimensions on top of the existing thermal data: **hotspot analysis,
metro impact and cooling/greening priorities**, plus **QGIS** and an **interactive web
dashboard**. LULC is not used anywhere.

## What was added

| Folder | What it is |
|---|---|
| `heatrisk/` | Python analysis package. One command runs everything: `python -m heatrisk.build` (~30 s). |
| `results/heatrisk/v1/` | Committed outputs: per-cell table, summary, metro, cooling, exposure, priority budgets. |
| `qgis/` | `heatrisk.qgz` QGIS project, `build_project.py` (PyQGIS script that builds it), and a step-by-step guide (`qgis/README.md`). |
| `web/` | The dashboard: a static website (MapLibre map), with no build step needed. |
| `data/heatrisk/` | Inputs fetched once from OpenStreetMap on 2026-12-01: 31 metro stations, 3,170 schools/clinics/bus stops, 228 lakes. |
| `gee/heatrisk/export_context.py` | Earth Engine script for population (GHS-POP 2020) and building height (Google Open Buildings 2016–2023). **Not run yet; needs an Earth Engine login.** |
| `tests/test_heatrisk.py` | 13 tests. |
| `docs/heatrisk/README.md` | Short technical write-up of methods and results. |
| `.github/workflows/pages.yml` | Optional: publishes the dashboard on GitHub Pages (a repo admin must turn Pages on). |

Nothing existing was edited except one line added to `.gitignore` (so the 25 MB generated
`qgis/heatrisk.gpkg` is not committed). The existing hotspot code in `analysis/change/hotspots.py`
is reused, not changed.

## How it works (plain version)

- **Data:** the team's thermal v2 release (Landsat, Jan–Apr, 2005/2010/2015/2020/2025) on the
  300 m grid, 12,211 cells.
- **Fair comparison across years:** each year's images have a different overall
  temperature, so every cell is compared with the corridor median for that year
  ("relative LST").
- **Hotspots:** Getis–Ord Gi\* per year (999 permutations, false-discovery rate 5%).
  "Persistent" means hot in 3 or more of 5 years; "emerging" means hot in 2025 but at most once before.
- **Metro:** cells within 800 m of the 16 Yellow Line stations are matched with look-alike cells
  2–8 km from any metro line (similar 2015 temperature, vegetation, built-up). We then compare
  how much each group warmed (difference-in-differences).
- **Cooling reach:** how much cooler cells next to lakes and dense trees are, and how far
  that reaches.
- **Exposure:** schools, clinics and bus stops (OpenStreetMap) inside hotspots.
- **Greening priority:** ranks settled cells by heat, how often they were hotspots, missing
  vegetation and facilities. It also gives an *indicative* cooling estimate.

## What we found

1. **930 cells are persistent hotspots** and **725 are new by 2025**. Built-up cells were
   **1.5 °C hotter** than the rest in 2025. The biggest hot patches are industrial and bare
   plotted land in the south (Jigani, Anekal, Attibele), which has few schools or clinics.
2. **The Yellow Line did not clearly heat its surroundings:** +0.20 °C, 95% range −0.16 to
   +0.53 °C, which includes zero. Areas near stations *look* +0.9 °C warmer, but they were
   already different in 2015. **Caveat:** the 2025 images (Jan–Apr) were taken before the
   line opened (10 Aug 2025), so this covers the construction years only.
3. **Lakes cool their neighbours by 3–5 °C, reaching about 1–1.8 km.** Dense trees
   cool by up to 1.4 °C, reaching about 0.3–0.9 km.
4. **Greening alone is a weak lever.** Raising vegetation in the top 100 priority cells
   (8.8 km²) gives only about 0.09 °C of indicative cooling. Protecting and restoring lakes
   matters more.
5. **Early warning:** a hot 2020 reading predicts which cells became new hotspots by 2025
   better than chance (AUC 0.67); the 2015→2020 trend does not (AUC 0.46).

## How to run it

```bash
# Python 3.11+ (3.12 recommended; the team's hotspot code needs esda 2.10)
pip install -r analysis/change/requirements-release.txt

python -m heatrisk.build              # analysis → results/heatrisk/v1, qgis/heatrisk.gpkg, web/data
python -m pytest -q tests/test_heatrisk.py

python -m http.server 8000 -d web     # dashboard → open http://localhost:8000
```

**QGIS:** open `qgis/heatrisk.qgz`. It needs `qgis/heatrisk.gpkg` next to it, which
`python -m heatrisk.build` creates. Then use **View → Panels → Temporal Controller** to
play the 2005→2025 animation, or **Project → Layouts → Heat-risk A3** for the print map.
More tasks (walking catchments, Hotspot Analysis plugin, old-toposheet lakes, 3D view)
are in `qgis/README.md`.

**Dashboard tabs:**
- **Heat:** a year slider at the bottom, and "Compare two years" for a swipe view.
- **Hotspots**
- **Metro:** charts plus each station; click a station to fly to it.
- **Greening:** a slider for how many cells to green.
- **About**

Click any cell to see its 20-year history.

## Checks done

- Full repo test suite: 261 passed (248 existing + 13 new), and lint is clean.
- The build was rerun on a second machine (ARM, Python 3.12, the project's pinned
  packages). Hotspot, metro, cooling and exposure results came out identical.
- Two bugs found that way are fixed: a Python 3.10 crash, and greening ranks that
  differed between machines for tied scores.
- The QGIS project was built and its layout exported headless with QGIS 3.34.
- The dashboard was checked in a real browser (desktop and phone sizes): every tab,
  cell click and compare mode.

## Not done / limits (be upfront about these in the report)

- **Population and building height** are not in yet. Run
  `python gee/heatrisk/export_context.py --project gis-landcover-bengaluru-515517` with
  Earth Engine logged in, then re-run the build. Population then replaces facility
  counts, and the "vertical growth vs sprawl" models run.
- The hotspots here are computed from the thermal v2 cell averages. This is **not** the
  issue #9 rerun, which still needs the exact rasters and Earth Engine access.
- Confidence ranges ignore spatial autocorrelation, so they are a bit too narrow.
- OpenStreetMap misses some facilities, so the counts are lower bounds.
- "Indicative cooling" is an association across cells, not a guaranteed effect.
- Land surface temperature is not the same as the air temperature people feel.

## Data credits

Landsat Collection 2 (USGS) · © OpenStreetMap contributors (ODbL) · Esri World Imagery
(dashboard basemap) · MapLibre GL JS (BSD-3) · Instrument Sans font (SIL OFL).
