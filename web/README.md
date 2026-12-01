# Corridor heat dashboard

An interactive map for the heat-risk analysis. It is a static site: HTML, CSS and JS, with
MapLibre GL JS 4.7.1 and the Instrument Sans font vendored in `vendor/`, so there is no build step.

## Run it locally

```bash
python -m heatrisk.build          # only needed after changing the analysis; refreshes web/data/
python -m http.server 8000 -d web
```

Then open http://localhost:8000. Opening `index.html` directly from disk won't load the data,
because browsers block `fetch` from `file://`.

## What it shows

| Tab | What you can do |
|---|---|
| Heat | Step through 2005–2025 with the year bar (or the ← → keys). Switch between temperature relative to the corridor median, absolute °C, NDVI, NDBI and 2015→2025 warming. Use **Compare two years** for a swipe view. |
| Hotspots | Gi* hot cells for the selected year, cells hot in 3 or more of 5 years, and cells new by 2025, with backtest figures. |
| Metro | Matched difference-in-differences around the 16 Yellow Line stations, the raw distance gradient, and per-station estimates. Click a station name to fly to it. |
| Greening | Choose how many cells to green. The map shows the top-ranked settled cells, with area, indicative cooling and the facilities inside them. |
| About | Sources, limits, and the commit the data was built from. |

Click any cell to see its five-year temperature history and details.

The satellite basemap (Esri World Imagery) and station-label glyphs (demotiles.maplibre.org)
load from the internet. Without them the map still works, just with a plain background and
no station labels.

## Publish on GitHub Pages

`.github/workflows/pages.yml` deploys `web/` when changes to `web/**` reach `main`. A repo
admin has to enable it once: **Settings → Pages → Build and deployment → Source: GitHub
Actions**.

## Licences

MapLibre GL JS is BSD-3-Clause (`vendor/maplibre/LICENSE.txt`). Instrument Sans is under the
SIL OFL 1.1 (`vendor/fonts/OFL.txt`). Map data is © OpenStreetMap contributors (ODbL).

### Comparable neighborhoods

In **Compare areas**, mark one connected group A (1–400 full 300 m cells).
Choose a baseline, a later outcome and a minimum gap between cell edges.
The search translates the footprint without rotation. It compares baseline
relative surface temperature, NDVI and NDBI using the standard deviation
across complete corridor cells. Each informative variable must balance
within 0.25 standard deviations. The closest balanced footprint is previewed
with a dashed outline. Applying it replaces group B and opens the outcome
report. Undo restores the previous B. This is an observational comparison.
