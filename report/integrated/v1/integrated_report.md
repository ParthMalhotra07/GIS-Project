# Electronic City–Anekal: mapped land cover and surface heat

Integrated review draft | 28 November 2026 | 2005, 2010, 2015, 2020, 2025

## Contribution and review status

Dayal Gupta owns imagery/preprocessing and implements Pulkit Pandey's assigned change/hotspot/integration workstream under the user's takeover instruction. Parth Malhotra retains authorship of labels, classifiers, maps and accuracy evidence. Navya Sharma retains authorship of LST, indices and producer environmental methods/statistics. Pulkit retains original workstream attribution. Original author files remain preserved; this integrated synthesis is assembled by Dayal.

All required downstream analyses and the real isolated pilot reproduction have run. This is a **reviewable technical draft**, not an independently approved submission. Producer season/execution/unit provenance, weak classification support, permutation/scale sensitivity and the legacy Navya boundary-mask difference remain explicit. No review is invented.

## Problem and objectives

Describe mapped land-cover transitions, seasonal daytime land-surface temperature clusters and their spatial association over the declared study rectangle. Reconcile missing-data footprints, test 300 m versus 600 m spatial scale, and supply auditable maps and a reproducible pilot. These descriptive comparisons do not establish that land-cover change caused heat or that the mapped trajectory equals ground truth.

## Study area, source products and verified footprints

The user-defined WGS84 rectangle is 77.55–77.85 E, 12.65–12.95 N, AOI `dayal-bbox-v1`. Analysis uses EPSG:32643, 1100 columns × 1120 rows, EE affine `[30,0,776640,0,-30,1433340]`. Eligible source pixel centres total 1,202,707; each contributes 900 m², giving 1082.4363 km². Fractional boundary-pixel areas are not used. The canonical 300 m squares retain stable global IDs; 600 m squares group exactly 20×20 source pixels from the same origin with distinct `S600_rNNN_cNNN` IDs.

| Contributor / release | Product / method | Season and limitation |
|---|---|---|
| Dayal final/v1 | Seven-band reflectance/LST stack and independent optical/thermal QA | Jan 1–Apr 1 exclusive; Landsat 5/8/9 adapters; 2025 mixes 8+9 |
| Parth aligned_v4 | Byte class_id: 1 built-up, 2 vegetation, 3 agriculture/barren, 4 water, 0 nodata | Exact execution season not embedded; source code uses Jan 1–Apr 30 exclusive |
| Navya manifest final; EE thermal/final/v1 | Named lst_c plus independent spectral-index masks | Jan 1–May 1 exclusive; 2025 Landsat 9 only; embedded execution/unit properties absent |

Dayal's verified preprocessing excludes adverse QA before scaling, preserves independent thermal/optical support and records scene inventories. Parth's selected RF classifier and held-out block-split metrics are retained with their original limitations. Navya's formulas use already-scaled reflectance and one Kelvin-to-Celsius subtraction; these products supply the new verified heat analysis.

The following masks are distinct and must not be interchanged:

| Footprint | Pixels | Area km² |
|---|---|---|
| Eligible study centres | 1,202,707 | 1082.4363 |
| Five-year common-valid LULC trend | 1,202,699 | 1082.4291 |
| 2005–2025 endpoint-valid LULC | 1,202,704 | 1082.4336 |
| Definitively tested thermal persistence at both scales | 1,202,707 | 1082.4363 |
| 300 m persistent AND endpoint-valid group | 94,782 | 85.3038 |

## Reproducible methods

### Land-cover transitions

Each pair counts all 16 starting/ending class combinations in order [1,2,3,4], retaining the unchanged diagonal. Pair validity is in-AOI AND valid class/mask in both years. Five-year trends use validity in all five years. Unknown exposed class codes, fractional classes and incompatible grids are rejected; nodata/masked pixels are not unchanged land. Integer counts are primary, followed by area conversion from the verified affine determinant. Built-up gain is 2/3/4→1, loss is 1→2/3/4 and net is gain minus loss; annual net units are km²/year.

### Annual heat Gi* and persistence

Cell means use finite unmasked Navya LST, excluding -9999. Eligibility is valid LST / eligible in-AOI pixel centres >=0.5; a partial boundary cell uses its actual denominator. Means remain Celsius for reporting and receive +273.15 once for the positive Kelvin Gi* input. Queen neighbours are built on canonical eligible cells, sorted by cell_id, with binary weights and self included exactly once. Islands and undefined cases are untested, not non-hotspots.

The implementation uses esda.G_Local with star=True, transform=B, seed42 and n_jobs1. Observed statistics and the library's analytical Zs are independently checked. Heating p=(1+count(actual simulated Gi* >= observed))/(B+1). BH is applied separately to valid tested statistics in each year; hot requires analytical z>0 and q<=0.05. Default folded-tail library p-values and permutation z-scores are not substituted. Five-year persistence requires five eligible AND five tested years and hot in at least three; missing/untested years produce null.

### Hotspot–transition synthesis and scale sensitivity

Inside means endpoint-valid source pixels in definitively persistent cells; outside means endpoint-valid pixels in definitively nonpersistent cells. Unknown persistence never becomes outside. Missing endpoint class is excluded first, then incomplete thermal coverage, untested/undefined persistence or a missing record. The within-group fraction is transition pixels / that group's valid pixels. Transition allocation is group transition pixels / the same transition's total across the two definitive groups. A zero denominator is missing, not zero.

The 600 m run recomputes eligibility, raw-temperature means, Queen adjacency, Gi*, annual BH, persistence and synthesis from source pixels. It never averages 300 m statistics or flags. Both scales use primary B999 and supplementary B4999, chosen before interpreting the rerun. Comparison uses eligible source-pixel areas rather than cell counts; additional group tables use the common definitively tested source-pixel footprint.

## Verified results

### Mapped class change

| Pair | Valid area km² | Built-up gain km² | Built-up loss km² | Net km² |
|---|---|---|---|---|
| 2005–2010 | 1082.4318 | 92.6721 | 205.9191 | -113.2470 |
| 2010–2015 | 1082.4318 | 81.6705 | 255.7530 | -174.0825 |
| 2015–2020 | 1082.4363 | 290.2752 | 42.0876 | 248.1876 |
| 2020–2025 | 1082.4336 | 29.0430 | 434.6802 | -405.6372 |
| 2005–2025 | 1082.4336 | 56.5362 | 501.3135 | -444.7773 |

The large mapped losses require Parth's source/classification review and are not established physical urban decline. Common-footprint class-area trends are shown in the figure atlas; their denominator differs from each pair's footprint.

### Verified Celsius summaries from Navya's products

These integration summaries are recomputed on the canonical in-AOI mask from the frozen Celsius rasters. They do not replace Navya's independently authored methods or imply harmonisation of her legacy regression tables.

| Year | Valid pixels | Mean °C | Median °C | Minimum °C | Maximum °C |
|---|---|---|---|---|---|
| 2005 | 1,202,669 | 36.330 | 36.411 | 23.529 | 48.918 |
| 2010 | 1,202,673 | 34.826 | 34.957 | 20.740 | 49.660 |
| 2015 | 1,202,707 | 38.007 | 38.216 | 22.140 | 52.454 |
| 2020 | 1,202,707 | 36.772 | 36.712 | 21.444 | 49.526 |
| 2025 | 1,202,692 | 36.753 | 36.726 | 20.032 | 51.201 |

### Annual heat and scale sensitivity

All 12,211 cells at 300 m and all 3080 cells at 600 m are coverage-eligible and tested in every year; no islands or undefined results occur in these full-study runs. Tested eligible area is 1082.4363 km² at both scales. Small missing-LST pixel counts (38, 34, 0, 0, 15) still remain excluded from means.

| Year | Hot area 300 m (km²) | Hot area 600 m (km²) | Hot cells 300 m | Hot cells 600 m |
|---|---|---|---|---|
| 2005 | 129.7827 | 89.6769 | 1467 | 256 |
| 2010 | 133.2288 | 69.3090 | 1507 | 202 |
| 2015 | 153.5283 | 135.2007 | 1733 | 378 |
| 2020 | 137.5173 | 90.1845 | 1555 | 264 |
| 2025 | 160.7184 | 141.9795 | 1815 | 408 |

Primary 300 m persistence is 970 cells / 85.3056 km²; 600 m persistence is 137 cells / 47.4012 km². Their common persistent overlap is 31.7754 km², and 69.1560 km² has different persistence labels on an identical definitive source-pixel footprint. Thus the scale difference here is not caused by different excluded area.

With B4999, persistence is 1162 cells / 102.6684 km² at 300 m and 188 cells / 64.9566 km² at 600 m. The B999 p floor is .001; B4999 lowers it to .0002. The 300 m persistence labels change in 204 cells between B values. These are material scale/permutation sensitivities; no claim of stable boundaries or selective promotion of significant cells is made.

### Endpoint transitions inside and outside persistent cells

| Scale / group | Endpoint-valid km² | Gain km² | Loss km² | Net km² |
|---|---|---|---|---|
| 300 m / persistent | 85.3038 | 2.2599 | 49.9779 | -47.7180 |
| 300 m / nonpersistent | 997.1298 | 54.2763 | 451.3356 | -397.0593 |
| 600 m / persistent | 47.4012 | 1.3896 | 26.1666 | -24.7770 |
| 600 m / nonpersistent | 1035.0324 | 55.1466 | 475.1469 | -420.0003 |

At 300 m, vegetation→built-up inside persistent cells counts **2,485 pixels / 2.2365 km²**. This is **2.6218% of the persistent group's valid comparison area**, but **3.9944% of that transition's total definitive-footprint area**. The two percentages answer different questions.

Inside plus outside counts reconcile with independently recomputed, restricted Phase 2 counts. In these data every thermal cell is definitive, so the synthesis footprint equals the unrestricted 2005–2025 endpoint-valid footprint. Three missing endpoint pixels (0.0027 km²) are excluded: two from the 300 m persistent group and one from the nonpersistent group. No pixel is assigned outside merely because persistence is unknown. Complete 16-combination tables exist for each group, both scales and both B values, including zero-count transitions.

## Classification, temperature and inference uncertainty

| Year | Published RF test OA | Test support: agriculture/barren | Test support: water |
|---|---|---|---|
| 2005 | 0.85 | 1 | 1 |
| 2010 | 0.85 | 0 | 1 |
| 2015 | 0.9 | 1 | 0 |
| 2020 | 0.7 | 0 | 1 |
| 2025 | 0.7 | 2 | 0 |

Each annual test set has only 20 observations. Spectral-threshold Landsat labels are not independent external validation; weak/absent class support limits confidence in apparent conversion, including large built-up losses. No unsupported confidence intervals or error-corrected areas are inferred.

These are clear-sky daytime land-surface temperatures, not air temperatures. Cloud sampling, sensor differences, acquisition counts and separate producer seasons constrain cross-year interpretation. Celsius units are supported by the declared contract, derivation and actual values; absent embedded asset properties do not establish independent calibration or exact historical execution.

Navya's legacy cell tables use 1,202,711 eligible pixels versus the canonical 1,202,707, with 46 boundary differences per year. Her producer regression/class summaries remain attributed and available for review, but are not silently treated as harmonised to this mask or used in synthesis. Formal producer/consumer agreement and independent review are pending. Pulkit's original plan/source-links ZIP was unavailable. No causal explanation, final submission approval or independent peer review is invented.

## Validation and actual isolated reproduction

All 16 transition entries, areas, marginals, gain/loss identities and group denominators reconcile. Scalar counting independently checks synthesis. The 600 m cells partition eligible source centres once, have unique resolution-aware IDs and no area overlap. Raw-pixel means/Kelvin, Queen/self, actual simulation p-values, independent SciPy BH and persistence records are checked. Spatial/CSV outputs reopen with correct geometry, fields and null treatment. There are 130 passing Python tests plus the existing JavaScript checks. The isolated checkout below ran the 128 tests present at its recorded commit; two additional provenance/alignment checks pass in the final suite.

A temporary clone at commit `57a27b2ae43614be10793078b2ab6835e8cefee3` created a fresh virtual environment and installed the pinned 70-package release environment. Source status was clean before and after. Ten manifest-bound real consumer TIFFs and their sidecars were transferred by exact hash; no credentials or cloud exports were copied/rerun. The full grid was actually regenerated, the real 2015–2020 transition pilot recomputed and independently checked, and the real 2020 hotspot pilot recomputed. All 2000 hotspot-pilot cells and their means/z/p/q/flags matched the reference within documented tolerance; the transition counts/areas matched. Frozen verified five-year annual statistics were reused to recompute persistence and synthesis; full five-year annual Gi* was not rerun in this isolated step. Actual records are in `results/change/phase4/reproduction/v1/`.

## Conclusions and review state

The implementation supplies reconciled mapped transitions, real annual heat inference, persistence and pixel-exact association tables, with area-based scale and permutation checks. Persistent area is appreciably smaller at 600 m on the same eligible footprint. That sensitivity and classification uncertainty preclude a strong causal urban-growth narrative. The technical package is review-ready; source provenance, classification interpretation, boundary-mask agreement and independent team review remain open before submission approval.

## Attributed source contributions and reproduction appendix

| Author / role | Preserved source section |
|---|---|
| Dayal Gupta — imagery/grid/QA | report/sections/dayal.md |
| Parth Malhotra — labels/classification | report/sections/parth.md |
| Navya Sharma — thermal/indices | report/sections/navya.md |
| Pulkit workstream implemented by Dayal — Phases 1–3 | report/sections/pulkit.md |
| Pulkit workstream implemented by Dayal — Phase 4 | report/sections/pulkit_phase4.md |

Original sections are preserved as the attributed contribution record, including historical milestone notes. Current verified release status, mask distinctions and caveats above govern this integrated draft. The figure atlas reuses verified source data and consistent class colours, with shared 20–55°C display limits and no temperature clipping. Editable SVGs, layout JSON and Python sources accompany 300-dpi exports. Scale bars, CRS, source versions, seasons and missing-data indications are retained.

```bash
python -m pip install -r analysis/change/requirements-release.txt
python -m analysis.change.phase4 validate --output results/change/phase4/final/v1
python -m analysis.change.reproduce_phase4 run --commit RECORDED_COMMIT --output /absolute/new/reproduction
python -m analysis.change.build_phase4_figures --output /absolute/new/maps
python -m analysis.change.build_phase4_report --figures maps/phase4/v1 --output /absolute/new/report
```

Set GIS_DATA_DIR to the transferred, manifest-bound consumer data directory. Existing output paths are protected. The release inventory identifies the exact producing commits and data hashes. Real reproduction records specify the actual committed revision rather than a guessed release tag. Tagging/publication remains a separate reviewed step.

## References

- USGS Landsat Collection 2 quality assessment: https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands
- Earth Engine Landsat 5 Collection 2 L2: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LT05_C02_T1_L2
- Earth Engine Landsat 8 Collection 2 L2: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2
- Earth Engine Landsat 9 Collection 2 L2: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_L2
- PySAL G_Local API and installed implementation: https://pysal.org/esda/stable/generated/esda.G_Local.html
- libpysal Queen API: https://pysal.org/libpysal/stable/generated/libpysal.weights.Queen.html
- SciPy BH verification API: https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.false_discovery_control.html
- Project source records: config/, manifests/, results/change/phase1–phase4/, results/prep/, results/lulc/, results/thermal/.

## Figure atlas

The following maps and figures carry their own legends, source versions, units, spatial/season context and coverage notes. Detailed per-cell/per-transition values remain in the versioned CSVs/GeoPackages.

![Study area and exact source-aligned analysis grids](../../../maps/phase4/v1/01_study_grid.png)

![Five target-year land-cover maps](../../../maps/phase4/v1/02_land_cover.png)

![Class areas on the all-years-common LULC footprint](../../../maps/phase4/v1/03_class_area_trends.png)

![Mapped land-cover transition matrices](../../../maps/phase4/v1/04_transition_matrices.png)

![Mapped built-up change and elapsed-year rates](../../../maps/phase4/v1/05_builtup_change.png)

![Clear-sky daytime surface temperature: one common scale](../../../maps/phase4/v1/06_surface_temperature.png)

![Annual 300 m heat hotspots: primary inference](../../../maps/phase4/v1/07_annual_hotspots.png)

![Five-year persistent heat patterns at two spatial scales](../../../maps/phase4/v1/08_persistence_scales.png)

![2005–2025 transitions and definitive persistent heat cells](../../../maps/phase4/v1/09_hotspot_transition_comparison.png)

![Heat-pattern sensitivity: compare areas on a shared footprint](../../../maps/phase4/v1/10_scale_and_permutation_sensitivity.png)

![Coverage and exclusions: pixels, cells and comparison footprint](../../../maps/phase4/v1/11_coverage_and_exclusions.png)

