# Dayal Phase 3 handoff

Use `manifests/dayal.csv` to select `scope=final`, `version=v1`,
`status=ready` for the desired year and product. The matching assets and
local files are named `stack_YYYY` and `qa_YYYY`.

| Year | Earth Engine asset suffixes | GeoTIFF filenames |
|---|---|---|
| 2005 | stack_2005, qa_2005 | stack_2005.tif, qa_2005.tif |
| 2010 | stack_2010, qa_2010 | stack_2010.tif, qa_2010.tif |
| 2015 | stack_2015, qa_2015 | stack_2015.tif, qa_2015.tif |
| 2020 | stack_2020, qa_2020 | stack_2020.tif, qa_2020.tif |
| 2025 | stack_2025, qa_2025 | stack_2025.tif, qa_2025.tif |

Earth Engine prefix `projects/gis-landcover-bengaluru-515517/assets/final/v1/`.
Local directory `/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/final/v1/`.
Use `$GIS_DATA_DIR/final/v1/` on another machine. The GeoTIFFs are outside Git.

## Grid and sources

- AOI `dayal-bbox-v1` is in `config/aoi.geojson`. Grid
  `DAYAL_32643_30M_BBOX_V1` is in `config/grid.json`.
- EPSG:32643, 1,100 columns × 1,120 rows. Bounds in metres in west, south,
  east, north order are `[776640,1399740,809640,1433340]`.
- Affine in Earth Engine order
  `[xScale,xShear,xOrigin,yShear,yScale,yOrigin]` is
  **`[30,0,776640,0,-30,1433340]`**.
- The pilot starts at zero-based column 300 and row 100 and is 400 × 500.
- January 1 inclusive to April 1 exclusive for every year. All scenes are
  USGS Landsat Collection 2 Tier 1 Level-2 L2SP. The scene table records
  Landsat 5 for 2005/2010, Landsat 8 for 2015/2020, and Landsat 8 and 9 for 2025.

## Loading and roles

Run `gee/prep/check_final_consumer.js` in Earth Engine Code Editor under your
own authorized account and compute project. It opens the stack and QA pair
for each year and requests data at the roof candidate. For local confirmation
use `gdalinfo "$GIS_DATA_DIR/final/v1/stack_2020.tif"` and the analogous QA path,
or use Rasterio's `read(masked=True)`. See `gee/prep/README.md` for producer
verification commands and dependencies.

- **Parth** selects `blue,green,red,nir,swir1,swir2` in that order. These are
  scaled Float32 reflectance. The aligned_v4 class-map assets share the exact
  grid. Asset alignment alone does not establish equivalent source imagery
  or season.
- **Navya** also selects `lst_k` in kelvin, with independent thermal validity.
  The QA band order is `n_opt,n_temp` as UInt16 counts. Valid zero means no
  observations. The stack uses -9999 nodata in the TIFF and per-band masks in
  Earth Engine. QA TIFFs use an internal AOI mask and have no nodata value.
  Existing thermal outputs were generated using Navya's separate source
  builder, which ends May 1 exclusive and uses Landsat 9 alone in 2025.
  Her workstream owns any decision to regenerate those outputs using this release.
- **Pulkit** can use the recorded full origin for 300 m cells of 10 × 10
  source pixels. The release mask uses pixel centers inside the AOI. Cell
  numbering and the ≥50% denominator still need consumer agreement. The Dayal
  coverage denominator is eligible in-AOI centers.

Final asset access for teammates remains pending. The repository contains later
checks of the pilot stacks in Navya's workstream. Those records do not identify
the credentials used and cover the pilots only. Phase 3 cloud checks used
Dayal's local Earth Engine OAuth.

## Verified coverage

All five stack and QA pairs reopened in Earth Engine and as GeoTIFFs. All ten
manifest rows are ready for producer delivery. The denominator is 1,202,707
eligible in-AOI centers per year.

| Year | Scenes | Joint optical valid | Thermal valid | Coverage in each group | LST range (K) |
|---|---:|---:|---:|---:|---:|
| 2005 | 8 | 1,202,669 | 1,202,669 | 99.99684% | 296.68–322.07 |
| 2010 | 7 | 1,202,673 | 1,202,673 | 99.99717% | 293.89–322.81 |
| 2015 | 4 | 1,202,704 | 1,202,704 | 99.99975% | 293.81–320.38 |
| 2020 | 6 | 1,202,707 | 1,202,707 | 100.00000% | 294.09–321.85 |
| 2025 | 18 | 1,202,699 | 1,202,699 | 99.99933% | 288.00–320.24 |

The 2015 and 2020 full-study TIFF windows match the pilots pixel for pixel.
A small number of QA-valid optical values fall outside 0–1, including
Landsat 5 SWIR1 outliers in 2005 and 2010. Use the recorded distribution
flags when interpreting tails. Per-band coverage, source dates, sample
values, task IDs and checksums are in `results/prep/phase3/`.
