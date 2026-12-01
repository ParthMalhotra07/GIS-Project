# Heat-risk extension: beyond land-cover change

This extension moves the project from "map land-cover change" to **where surface heat
builds up, who is exposed, what drives it, and where cooling would help most**. It uses
the committed thermal v2 release (`results/thermal/release/navya_thermal_stats_v2_shared_contract_v2_lulc_v8`)
on the 300 m lattice (`analysis/change/cells.gpkg`, 12,211 cells). Land cover (LULC v8) is
deliberately not used, because its class marginals are implausible (see `docs/acceptance/`).

| Part | Code | Output |
|---|---|---|
| Analysis | `heatrisk/` (`python -m heatrisk.build`) | `results/heatrisk/v1/` |
| QGIS | `qgis/build_project.py`, `qgis/README.md` | `qgis/heatrisk.qgz` (+ generated `qgis/heatrisk.gpkg`) |
| Dashboard | `web/` | static site, see `web/README.md` |
| Earth Engine (optional) | `gee/heatrisk/export_context.py` | `data/heatrisk/context_per_cell.csv` (population, building height) |
| Inputs fetched once | `data/heatrisk/` | 31 metro stations, 3,170 OSM facilities, 228 lakes ≥ 2 ha (OSM, 2026-12-01) |

Composites differ between years (season, sensor), so all cross-year comparisons use
**relative LST**: the cell's LST minus the corridor median for that year.

## Findings (build of 2026-12-01, 999 Gi* permutations)

**1. Hotspots.**
- Gi* finds 1,320–1,734 hot cells per year (BH q < 0.05). 930 cells are hot in at least
  3 of 5 years, and 725 are new by 2025.
- Settled cells average +0.7 to +1.5 °C above other cells (+1.5 °C in 2025). 69% of
  persistent hotspots are settled by our rule, but they hold very few OSM schools or
  clinics. Most are high-NDBI industrial or bare-plot land in the south, around
  Jigani–Anekal–Attibele.
- *Backtest:* among cells not hot in 2015 or 2020, a high 2020 relative LST anticipates
  the 489 new 2025 hotspots (AUC 0.67). The 2015→2020 trend does not (AUC 0.46).

**2. Metro (Yellow Line).**
- Matched difference-in-differences gives 2015→2025 extra warming within 800 m of
  stations of **+0.20 °C, 95% CI [−0.16, +0.53]**: no clear effect. The placebo
  (2005→2015) is +0.21 °C with a CI that also spans 0.
- The raw gradient looks strong (+0.9 °C within 1 km vs −0.9 °C at 4–8 km). It largely
  reflects that station areas were already different in 2015.
- The Jan–Apr 2025 composite precedes the 10 Aug 2025 opening, so this covers the
  construction period only.

**3. Cooling reach.**
- Lakes: cells next to the 8–25 water cells are 3.0–5.3 °C cooler than the far field,
  and the effect fades within about 0.9–1.8 km.
- Dense vegetation (top NDVI decile): adjacent cells are up to 1.4 °C cooler, with a
  reach of about 0.3–0.9 km.

**4. Greening priority.**
- 4,051 settled cells are ranked on heat, hotspot persistence, vegetation deficit and
  exposure.
- The cross-sectional association is −0.53 °C per unit NDVI (controlling for NDBI,
  R² 0.59). Raising NDVI to 0.45 in the top 100 cells (8.8 km²) gives only about
  **0.09 °C** indicative cooling.
- Greening alone is a weak lever. Protecting and restoring lakes shows much larger
  local cooling.

**5. Vertical growth and population.** Not run yet. These need
`gee/heatrisk/export_context.py`, which requires an authenticated Earth Engine session.
After that, re-run the build: population then replaces facility counts in exposure and
priority, and the height-vs-footprint models run.

## Limits

- Hotspots are computed from thermal v2 cell means. This is **not** the issue #9 spatial
  rerun, which still needs the exact rasters.
- Standard errors and bootstrap intervals ignore spatial autocorrelation, so they are
  optimistic.
- OSM completeness varies, so facility counts are lower bounds.
- Indicative cooling is an association, not a causal estimate.
- Dry-season (Jan–Apr) daytime LST is not air temperature.

## Reproduce

```bash
pip install -r analysis/change/requirements-release.txt   # numpy, scipy, pyproj, geopandas, esda …
python -m heatrisk.build                  # ~30 s; writes results/heatrisk/v1, qgis/heatrisk.gpkg, web/data
python3 qgis/build_project.py             # with PyQGIS; writes qgis/heatrisk.qgz
python -m pytest -q tests/test_heatrisk.py
python -m http.server 8000 -d web         # dashboard at http://localhost:8000
```
