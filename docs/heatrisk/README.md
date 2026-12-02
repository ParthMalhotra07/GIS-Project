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
| Population source | `analysis.upgrade.population_source` | Native JRC population crop and manifest |
| Building source | `heatrisk.building_source` | `data/heatrisk/context_per_cell.csv` and source metadata |
| Inputs fetched once | `data/heatrisk/` | 31 metro stations, 3,170 OSM facilities, 228 lakes ≥ 2 ha (OSM, 2026-12-01) |

Composites differ between years (season, sensor), so all cross-year comparisons use
**relative LST**: the cell's LST minus the corridor median for that year.

## Findings (build of 2026-12-01, 999 Gi* permutations)

**1. Hotspots.**
- Gi* finds 1,320–1,734 hot cells per year (BH q < 0.05). 930 cells are hot in at least
  3 of 5 years, and 725 are new by 2025.
- Settled cells average +0.6 to +1.5 °C above other cells (+1.5 °C in 2025). About 70% of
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
- The separate January–April 2025 to 2026 analysis compares common clear Landsat
  support at the same matched cells. The post-opening contrast is −0.11 °C, with a
  95% station-bootstrap interval of −0.41 to +0.19 °C. This comparison is observational.
- The walking layer uses Valhalla's OpenStreetMap pedestrian graph from mapped
  station points. BTM Layout has a flagged snap near the flyover and needs entrance
  verification. The thermal comparisons use straight-line station buffers.

**3. Cooling reach.**
- Lakes: cells next to the 8–25 water cells are 3.0–5.3 °C cooler than the far field,
  and the effect fades within about 0.9–1.8 km.
- Dense vegetation (top NDVI decile): adjacent cells are up to 1.4 °C cooler, with a
  reach of about 0.3–0.9 km.

**4. Greening priority.**
- 4,526 settled cells are ranked on heat, hotspot persistence, vegetation deficit and
  estimated residential population.
- The cross-sectional association is −0.53 °C per unit NDVI (controlling for NDBI,
  R² 0.59). Raising NDVI to 0.45 in the top 100 cells (8.8 km²) gives only about
  **0.09 °C** indicative cooling.
- Greening alone is a weak lever. Protecting and restoring lakes shows much larger
  local cooling.

**5. Population exposure.** Native 2020 JRC population counts were allocated to
AOI-clipped analysis cells by source-pixel overlap, with conservation checked against
an independent AOI integral. The persistent and emerging footprints contain about
34,671 and 62,395 estimated 2020 residents respectively. The exposure year describes
the population epoch and the hotspot year describes the mapped heat footprint.

**6. Building height and footprint proxy.** The 2016 and 2023 public Open Buildings
rasters were sampled at 20 m and aggregated to the full 300 m lattice squares. Mean
building confidence is a footprint proxy. Mean height uses sampled pixels with
confidence above 0.5 and positive height. Of 12,211 cells with presence in both years,
5,994 had height at both endpoints. The joint change model explains about 0.3% of
2015–2025 relative LST change. For 2025 relative LST, height adds about 3.1 percentage
points of in-sample explained variance across 7,378 cells. The periods differ and the
model assumes spatially independent errors, so these are exploratory associations.
[Technical output and source provenance](../../results/heatrisk/v1/vertical.json)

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
python -m heatrisk.walking
python -m heatrisk.post_opening --output results/heatrisk/v1/metro_post_opening.json
python -m heatrisk.building_source
python -m heatrisk.build                  # ~30 s; writes results/heatrisk/v1, qgis/heatrisk.gpkg, web/data
python3 qgis/build_project.py             # with PyQGIS; writes qgis/heatrisk.qgz
python -m pytest -q tests/test_heatrisk.py
python -m http.server 8000 -d web         # dashboard at http://localhost:8000
```
