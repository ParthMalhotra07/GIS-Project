# F02 population-weighted surface heat exposure

The backend is fixture-tested. The public 2020 population input is prepared and passed native grid, mask and conservation checks. The real F02 run is blocked at the missing G00 thermal release. There are no real exposure ranks, hotspot resident estimates or heat model metrics from this milestone.

## Population source

The source is the European Commission Joint Research Centre GHS-POP R2023A V1.0 2020 epoch at 100 m in World Mollweide, ESRI:54009. The raster measures modelled residential counts per pixel. The official tile index intersects the study boundary in tile R8_C26 only. Source observation year and download date are recorded separately. [JRC data product](https://doi.org/10.2905/2FF68A52-5B5B-4A22-8F40-C41DA8332CFE) · [JRC tile index](https://ghsl.jrc.ec.europa.eu/download/GHSL_data_54009_shapefile.zip) · [JRC population tile](https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_POP_GLOBE_R2023A/GHS_POP_E2020_GLOBE_R2023A_54009_100/V1-0/tiles/GHS_POP_E2020_GLOBE_R2023A_54009_100_V1_0_R8_C26.zip)

The downloaded archive SHA-256 is `04e4b4832a9874c8a357b6ec9840c3712de2ea28f95aed3977d39acf5a1a3787`. The crop is a 355 × 370 native-grid window, including a one-pixel margin. All bands and mask values match the corresponding source window exactly. The manifest, crop and input QA JSON live in the ignored directory `GIS_DATA_DIR/upgrade/ghsl-2020-r2023a/`. The manifest records both archive and crop checksums.

For each native pixel, the pipeline distributes its count by the fraction of its equal-area footprint that intersects each cell. This assumes uniform distribution within each source pixel. One direct integral clips native pixels to the union of the cells. The other sums individual cell allocations. All 12,211 canonical analysis cells had at least 90% valid population coverage. The absolute difference between the two estimates was about 8.6 × 10⁻⁹ people, within the configured tolerance. A manual check for `r055_c055` summed 20 native-pixel contributions to 428.5491 estimated residents before considering any heat data. This is a modelled residential count, with precision shown for reproducibility.

## Exposure method and outputs

Both population and thermal coverage must be at least 0.80 of the cell area on their respective source geometries. The sensitivity run recomputes the eligible cohort and reference at 0.90. The heat reference is the lower in-AOI-area-weighted median LST of eligible cells. Exposure in person·°C is estimated residential count multiplied by positive LST excess above that reference. Rank all three scores on the same eligible set with ascending cell ID ties. Coverage is evaluated independently by layer, so subcell population and heat observations can have different spatial support. The surface temperature observations represent clear-sky daytime conditions. The proxy does not estimate personal exposure or a health threshold.

The runner writes primary and sensitivity CSVs, a spatial rank layer, a comparison PNG and a provenance manifest. The summary includes conservation, excluded area and known population, top-K overlap and the three largest observed rank shifts when available. It reports eligible annual hotspot residents only when annual hotspot labels exist. The historical persistence summary requires definitive labels in all five observation years and uses the inherited threshold of at least three hot years. Absent or incomplete labels leave a cell's persistence unknown. These are 2020 residents estimated within a historically defined footprint. Counts remain estimates.

## Reproduce

```sh
python -m analysis.upgrade.population_source \
  --archive /private/tmp/gis-f02-jrc-r8-c26.zip \
  --output GIS_DATA_DIR/upgrade/ghsl-2020-r2023a --download-date 2026-11-28

python -m analysis.upgrade run-exposure \
  --release results/upgrade/upgrade-pilot-v1 \
  --population-manifest GIS_DATA_DIR/upgrade/ghsl-2020-r2023a/population_manifest.json \
  --thermal-review /path/to/reviewed-2020-thermal.json \
  --config config/upgrade_exposure.json --output results/upgrade/exposure-pilot-v1
```

For a fresh source download, use the actual download date. Release directories must be new. A successful real calculation requires the 2020 LST release and a thermal review JSON with `input_manifest_sha256`, `year` equal to 2020, `validation_status` equal to `validated`, `reviewer` and `evidence`. Navya should review source identity, season, Celsius, mask and support on the exact release. A successful computation remains scientifically `not_evaluated` until its real rows and rank shifts are independently checked. The attempted real run wrote `/private/tmp/gis-exposure-real-status/exposure_summary.json` with `missing_thermal_release`.

## Verification and handoff

The tests verify fractional allocation across multiple cells, count conservation, valid zero versus missing support, weighted reference, zero excess, ranking ties and shifts, sensitivity exclusion, unknown hotspot coverage and the CLI blocked status. Fixture artifacts are in `/private/tmp/gis-exposure-final/test_exposure_cli_and_blocked_0/fixture-exposure/`. The full suite passed 149 Python tests and the Node suite passed one JavaScript test. Repository base is main at `68c989accdcc0de7fe2db10d9cc478ba6ae59079`. The selected 0.80/0.90 coverages and 10/25/50 top-K comparisons are versioned plan defaults. The next independent feature by the dependency order is F04 when a dated facility inventory and thermal support are available. F03 requires independent transition validation.
