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

### Comparable neighborhoods

In **Compare areas**, mark one connected group A (1–400 full 300 m cells).
Choose a baseline, a later outcome and a minimum gap between cell edges.
The search translates the footprint without rotation. It compares baseline
relative surface temperature, NDVI and NDBI using the standard deviation
across complete corridor cells. Each informative variable must balance
within 0.25 standard deviations. The closest balanced footprint is previewed
with a dashed outline. Applying it replaces group B and opens the outcome
report. Undo restores the previous B. This is an observational comparison.

### Historical forecast challenge

Open Forecast to inspect a top-100 ranking generated from 2015 and 2020
measurements. Reveal 2025 to map hits, misses and false alarms. Switch the
ranking to compare both trained models with the 2020 relative-LST baseline.

Regenerate the browser artifact with `python -m heatrisk.forecast` from the
repository root using the release Python dependencies. The input is the
published, rounded heat-risk cell table. Features are cutoff-year relative
temperature and three indices, plus five-year changes. A finite Gi* z-score
identifies a tested cell. The development comparison trains at cutoff 2010
and evaluates at cutoff 2015 on reserved 3 km spatial blocks with a 600 m
training buffer. The winner is frozen by development average precision.
Final fitting uses both earlier windows, and 2025 outcomes are used only
for historical evaluation. The scores are ranks within this corridor.

### Satellite evidence and independent review

Open **Forecast → Inspect dated satellite examples** for six illustrative
logistic-regression outcomes (two hits, misses and false alarms each). The
swipe compares Copernicus Sentinel-2 L2A RGB observations on 14 March 2020
and 15 March 2025. The central 300 m footprint contains 900 displayed 10 m
pixels. Common clear support requires SCL class 4, 5 or 6 on both dates.
Candidate vegetation loss is SCL 4 → 5 on that support; SCL originates
at 20 m. Percentages require at least 80% common clear coverage. These
examples illustrate model outcomes and cannot estimate corridor-wide
land-cover accuracy. Rebuild with
`python gee/heatrisk/export_change_patches.py` (public Earth Search / Sentinel COGs).

Open **About → Open blind review studio** for the frozen 300-pixel
probability sample in 2020 and 2025. The separate review page draws a
projected 30 m footprint over the dated Esri Wayback release recorded
at that point. Tile access requires internet. Missing imagery can be
recorded as uninterpretable. Drafts and frozen responses stay in browser
storage. JSON exports preserve revision IDs for idempotent imports. CSV
is available for analysis. Reveal the map and AI comparison only after
submitting an independent response. This workflow does not itself produce
an accuracy estimate. Rebuild the queue with
`python gee/heatrisk/export_review_queue.py`.

With an authorized Earth Engine project, pass `--ee-project PROJECT_ID` to
the patch exporter to add Dynamic World overlays for the same tile and dates.
This path requires one matching dated image per scene and ≥0.60 top-class
probability on each date. It intersects confidence coverage with the common
Sentinel clear mask and reports vegetation loss and built-up gain separately.
The committed examples use the public Sentinel scene-classification method.

### Allocation, Scale and Ask

- **Allocation** compares a manual selection with a computed shortlist at the same cell budget. Click eligible cells or import Group A. Heat maximizes positive 2025 relative LST times eligible area. Facilities maximizes mapped sites inside selected cells. Zones maximizes distinct origin-aligned 3 km blocks, then heat. The lists remain independent, so full overlap is possible. Export includes the objective, budget and individual cell measurements.
- **Scale** compares the original 300 m lattice with 600 m and 900 m parents. Rebuild with `python -m heatrisk.scale_sensitivity`. Use thermal v2 joint-valid pixel weights. A parent with unobserved positive support is withheld. The generator reruns Queen Gi*, 999 permutations and BH adjustment annually, checks the 300 m hotspot release, uses the published 300 m priority ranks, and reranks larger eligible units using population aggregated from the published cell table. At each scale it selects the ranked prefix closest to the original top-100 footprint area. Area overlap is intersection divided by union on common support. Geographic blocks and parent units follow the existing projected grid.
- **Ask** answers supported questions using the actual A/B selection and allocation scenarios. Results include units, contributing-cell counts for group metrics and a downloadable snapshot. The assistant works offline after local assets load. Facility counts refer to the OSM inventory across all observation years.
