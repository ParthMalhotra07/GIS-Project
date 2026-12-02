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
| Metro | Compare 800 m pedestrian catchments with straight-line buffers, read the pre- and post-opening matched estimates, and select a station to fly to it. |
| Greening | Choose how many cells to green. The map shows the top-ranked settled cells, with area, indicative cooling and the facilities inside them. |
| About | Sources, limits, and the commit the data was built from. |
| Compare areas | Mark separate A and B groups by clicking cells, selecting opposite rectangle corners, or adding visible hotspots. Open the comparison dashboard for yearly means, facility totals, differences and five-year histories. Export the marked cells as CSV. Groups persist in this browser. |
| Exposure | Overlay education, health and bus-stop locations on yearly, persistent or emerging hotspots and view estimated 2020 residents in the selected footprint. |
| Cooling | Explore water and dense-vegetation distance bands by year, with relative temperature and the number of cells in each band. |

Click a cell for its five-year history, selected-year indices and greening score contributions. Swipe comparison shows both years and their difference. The Greening tab includes a ranked, downloadable shortlist. Map tools provide cell and station search, layer opacity, a study-area reset and a shareable view link.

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
