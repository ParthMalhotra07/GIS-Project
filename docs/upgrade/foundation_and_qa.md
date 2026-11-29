# M1 shared features and land-cover QA

G00 and the F01 screening rules have a fixture-tested implementation. The real 2015–2020 pilot is blocked by source access. The screening gates for scientific interpretation remain blocked pending independent reference review. Audited base is main at 68c989accdcc0de7fe2db10d9cc478ba6ae59079. The release records the checked-out commit and source hashes for the working-tree implementation.

## Build and verify

```sh
python -m pip install -r analysis/upgrade/requirements.txt
python -m pytest -q tests/change/test_upgrade.py --basetemp=/tmp/gis-upgrade-fixture
python -m analysis.upgrade build-features --config config/upgrade_pilot.json --output results/upgrade/upgrade-pilot-v1
python -m analysis.upgrade validate-release --release results/upgrade/upgrade-pilot-v1
python -m analysis.upgrade run-qa --release results/upgrade/upgrade-pilot-v1 \
  --config config/upgrade_qa.json --output results/upgrade/upgrade-pilot-v1-qa-v1
```

The test generates its own inputs and exercises all three CLI commands. Its fixture-only input manifest, feature release and QA artifacts appear under `test_cli_release_and_qa0` in the chosen temporary test directory. The real pilot config specifies the exact archived 2015/2020 aligned_v4 and Navya final Celsius TIFF copies by SHA-256. Transfer those files into the configured relative locations. A newly transferred copy with different bytes requires producer provenance verification and a separately versioned config and release. A real full-scope config covers all five target epochs. Each band descriptor carries its source raster grid ID, producer version and asset ID, SHA-256, explicit units and acquisition-window evidence. Add full four-band environmental TIFFs with each band's mask for index screening. Missing bands or years have explicit availability and null values.

To reuse annual Gi* rows, supply the optional `hotspots` object with `path` to `annual_cells.csv`, `run_path` to the matching `run.json` and `run_sha256`. The run binds the raster SHA-256 by year and the CSV checksum. The primary hotspot footprint was computed on the full AOI and a separate centre-based denominator with a 50% threshold. Subsetting exported rows to the pilot window preserves those full-AOI labels and their inference context. The supplied pilot config leaves the optional hotspot input unset.

## Export dictionary

| Export | Row key and content |
|---|---|
| `cells.geojson` | Cell ID with release/grid/fixture identity, clipped WGS84 display geometry, projected area in AOI, area represented by centre-eligible pixels, and source-centre count |
| `cell_year.csv` | Cell and year. Four area-weighted class fractions; Celsius LST mean; index means and raw extrema; LULC, thermal, each index and all-index support in pixels, m² and fraction. Optional hotspot flag, analytic Z, upper-tail permutation P, and inference status |
| `cell_period.parquet` | Cell, first/last epoch and support ID. Joint pixel count, area and coverage. Start/end class fractions, gross nonbuilt→built, vegetation→built, vegetation persistence, and built/vegetation deltas. Pair supports are `lulc_pair` and `lulc_lst_pair`. The second additionally includes both jointly sampled Celsius means and their delta. A `lulc_triple` has a middle year and three jointly sampled class compositions for reversal screening |
| `release_manifest.json` | Input versions, band checksums and timing, configuration and implementation hashes, identity, method, units, output hashes and validation state |
| `qa_flags.csv`, `anomalies.geojson` | Cell-level flags with rule, threshold, evidence, review state and corresponding map layer |
| `classification_qa_metrics.json`, `reference_audit.csv` | Explicit gate and screening support per consecutive period, class disappearance on common area, and an independent reference audit schema. The current reference table is empty and independent accuracy fields are null |
| `qa_manifest.json`, `qa_report.md` | Input release checksum, QA configuration/code identity, output checksums and scientific state |

The AOI is densified and projected with the existing grid helper. The denominator is clipped in-AOI area. Eligibility retains the existing pixel-centre contract, so AOI slivers with centres outside contribute to the denominator only. Values for represented boundary pixels are weighted by their clipped area. Missing observations do not contribute to means. Empty valid support and absent inputs remain distinguishable. The legacy frozen centre-count areas and Gi* calculations retain their original denominator. Valid ratios are carried through with their raw extrema. Out-of-range extrema trigger QA review without clipping; a complete pixel-level root-cause analysis still needs raw reflectance and QA.

## Fixture manual check

Cell `r000_c000` has 17,640 m² of projected AOI area. One water pixel covers 720 m², giving an annual water fraction of 720 / 17,640. The 2015–2020 LULC/LST support excludes that pixel and one other 900 m² pixel using different thermal masks at each date. The 18 common pixels cover 16,020 m². LST on them is 20 °C at baseline and 24 °C at follow-up, giving +4 °C. Independent annual means would include a deliberately different value at baseline. The three-cell fixture yields nine annual rows and fifteen period rows. All three cells are eligible in both classification screens. One reversal, one large loss, one class disappearance and an NDVI maximum of 1.25 are identified. These values describe generated test inputs.

## Independent audit and release gates

- **Classification, Parth with independent reviewers.** Freeze a class and transition sampling design before final outcome assessment. Use geographically separated strata spanning flagged and non-flagged cells, stable cover, gains, losses and rare water. Keep stable sampling frame IDs and recorded selection probabilities, review dated imagery with documented source/license, and record reviewer confidence and ambiguous labels. Report class producer's/user's accuracy and separate transition agreement with support. Use sampling weights for study-level estimates under disproportionate selection and spatially appropriate uncertainty. Approve period-specific pass criteria before opening final reference labels. Reference ingestion and independent accuracy calculation remain pending.
- **Real pilot, Dayal/Parth/Navya.** Obtain the four archived TIFFs in the pilot config or equivalent authorized versions. Run the pilot, verify a cell from the source pixels against prior producer aggregates on each method's denominator, and record the real support totals. Add the raw indices, acquisition evidence and optical/thermal QA for the full audit. The attempted CLI run failed on missing `lulc_2015.tif`.
- **F02, Pulkit/Navya.** The JRC product `JRC/GHSL/P2023A/GHS_POP/2020` provides modelled residential counts per 100 m source cell, with source attribution required. Obtain a native-grid AOI extract retaining the validity mask and valid zeros. Validate the extract and a same-scope 2020 thermal release before proceeding to F02. [Earth Engine product catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GHSL_P2023A_GHS_POP)
- **Dependent analyses.** F03/F10/F11 remain blocked for real conversion-dependent analysis. F04/F06 also need dated inventories, F05 needs exposure and trustworthy suitability inputs, and F09 needs a validated thermal/hotspot release and a frozen evaluation protocol.

## Executed verification

- `python -m pytest -q tests gee/thermal/tests --basetemp=/private/tmp/gis-upgrade-final` in the temporary Python 3.12 environment passed 146 tests, including 16 upgrade tests. No failures or skips. The suite emitted 11 warnings from the legacy projected geometry helper and hotspot library tests.
- `node --test tests/prep/test_build_stack.cjs` passed one JavaScript test file.
- The real pilot build command exited 1 before publishing a release because the 2015 classified TIFF was absent. No real spatial coverage or new performance values were computed.
- Fixture artifacts from the end-to-end test are under `/private/tmp/gis-upgrade-final/test_cli_release_and_qa0/`. The release and QA manifests distinguish the generated test rasters from producer assets.

The code is in `analysis/upgrade/`, with the real pilot input descriptor and proposed screening thresholds in `config/upgrade_pilot.json` and `config/upgrade_qa.json`. Tests are in `tests/change/test_upgrade.py`. Proposed thresholds are versioned screening rules based on the plan and are pending scientific approval. The next independent analytical feature in priority order is F02 once its input checks pass.
