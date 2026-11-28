# Mapped land-cover transitions — Phase 2

**Original workstream assignment:** Pulkit Pandey (BT2024060).

**Implementation and this section:** Dayal Gupta (BT2024167), taking over
Pulkit's Phase 1–2 implementation on 2026-11-27 at the user's instruction.
Parth Malhotra retains authorship of classification inputs and accuracy evidence;
Dayal's existing imagery/grid and Navya's environmental contributions are preserved.
No previous Pulkit report section existed in this checkout.

## Methods and inputs

Five final LULC Earth Engine images were explicitly selected from
`manifests/parth.csv`, version **aligned_v4**, years 2005, 2010, 2015, 2020 and
2025. Each has one Byte `class_id` band: 1 built-up, 2 vegetation,
3 agriculture/barren, 4 water; 0 is nodata. Producer commit `c192b14` is a
manifest declaration; the assets do not expose sufficient execution/season
properties to independently prove that provenance. Local consumer GeoTIFFs
were downloaded from these exact assets with the original per-pixel mask
transported separately. Parth's Drive TIFF copies were not reopened. Producer
maps, labels, classifiers, metrics and manifests were not modified.

All inputs match Dayal's full-study `DAYAL_32643_30M_BBOX_V1`,
AOI `dayal-bbox-v1`, EPSG:32643, 1100 columns × 1120 rows, EE affine
`[30,0,776640,0,-30,1433340]`. Validation compares all six coefficients,
dimensions, bounds, band descriptions, nodata, masks and unmasked class codes.
Historical aligned_v2/v3 dimensions of 1099×1119 remain excluded. No reprojection
or independent raster alignment was introduced.

Eligibility follows Phase 1: in-domain source pixel centres inside/on the WGS84
AOI, computed by inverse projection. A pair uses the intersection of eligibility
and the two years' valid class/mask pixels. The trend uses the same intersection
across all five years. Missing observations are excluded and never classified
as unchanged. Area is integer pixel count × 0.0009 km², after verifying the
projected affine determinant is 900 m². No fractional boundary areas or 300 m
cell coverage threshold enter these pixel-level calculations.

The windowed implementation counts all 16 combinations in fixed order 1..4,
rows=start and columns=end. Diagonal counts are unchanged mapped land. Gross
built-up gain sums classes 2/3/4→1, gross loss sums 1→2/3/4, and net is gain−loss.
Annual net change divides net area by elapsed years, in km²/year. Optional total
percentage change uses starting built-up area as denominator and is missing if
that denominator is zero. It is not a compounded annual metric.

## Observed pairwise results

Eligible footprint: **1,202,707 pixels, 1082.4363 km²**. Values below are rounded
to four decimal places; CSV integer counts are the primary results.

| Comparison | Valid pixels | Excluded pixels | Valid area km² | Built-up gain km² | Built-up loss km² | Net built-up km² | Annual net km²/year |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2005→2010 | 1,202,702 | 5 | 1082.4318 | 92.6721 | 205.9191 | -113.2470 | -22.6494 |
| 2010→2015 | 1,202,702 | 5 | 1082.4318 | 81.6705 | 255.7530 | -174.0825 | -34.8165 |
| 2015→2020 | 1,202,707 | 0 | 1082.4363 | 290.2752 | 42.0876 | 248.1876 | 49.6375 |
| 2020→2025 | 1,202,704 | 3 | 1082.4336 | 29.0430 | 434.6802 | -405.6372 | -81.1274 |
| 2005→2025 | 1,202,704 | 3 | 1082.4336 | 56.5362 | 501.3135 | -444.7773 | -22.2389 |

These are outputs of the supplied maps, including substantial mapped built-up
declines. They are **not established real-world urban decline**, nor evidence
of a causal mechanism. Parth should review the large losses and source release
before interpreting them. Counts have not been changed to impose an expected
growth trajectory.

## Five-year common-footprint areas

The identical common footprint contains **1,202,699 pixels**, **1082.4291 km²**,
fraction **0.9999933483383734** of eligible centres. Eight pixels are excluded
from this trend. Only these areas form a directly comparable time series.

| Year | Built-up km² | Vegetation km² | Agriculture/barren km² | Water km² |
|---|---:|---:|---:|---:|
| 2005 | 705.5496 | 362.8242 | 1.7145 | 12.3408 |
| 2010 | 592.3044 | 488.3778 | 0.0000 | 1.7469 |
| 2015 | 418.2219 | 604.3104 | 59.8968 | 0.0000 |
| 2020 | 666.4095 | 385.5555 | 19.4607 | 11.0034 |
| 2025 | 260.7723 | 712.4499 | 109.2069 | 0.0000 |

Zero mapped class area on a nonempty footprint means that class was absent in
that map/footprint, not that it was independently proven absent on the ground.
Pairwise class marginals are separately labelled in `class_area.csv`; they
must not be substituted into this common-footprint series.

## Validation and provenance

The real 2015→2020 pilot uses the accepted global window at row 100, column 300,
500 rows × 400 columns from the verified final rasters. All 200,000 centres
are pair-valid; 199,997 are common-valid across five years. Independent Python
Counter counts match all 16 transitions, with direct class/mask records for an
8×12 subwindow and explicit sampled pixel coordinates. Pixel area was checked
independently from raster metadata. This pilot passed before the full study ran.

For every full comparison, the 16 counts equal pair-valid pixels, row/column
marginals equal directly counted start/end classes, transition areas reconcile,
gain−loss equals ending−starting built-up, and unchanged plus mapped-change
counts partition valid observations. All persisted tables were reopened and
reconciled; all five common class-area totals use the identical denominator.
The implementation passed 107 Python tests and existing JavaScript checks,
including clearly labelled synthetic cases kept separate from real outputs.

Reproducible outputs:
[`results/change/phase2/final/v1/`](../../results/change/phase2/final/v1/run.json).
The directory contains the transition, class-area, built-up and coverage CSVs,
machine-readable validation, input audit and run metadata. The baseline Git
commit is recorded as `4eaf646388b9dde041b6122fa676e2cb38917ab6`; the producing
implementation remains uncommitted and is identified by exact source snapshots
and SHA256 hashes. No producing-code commit or teammate review is fabricated.
See [`Phase 2 validation`](../../results/change/phase2/validation.md) and
[`analysis commands`](../../analysis/change/README.md).

## Classification limitations and remaining review

Parth's published selected-family RF test OA is 0.85, 0.85, 0.90, 0.70 and
0.70 for 2005–2025, based on 20 held-out observations per year. These are the
published classifier metrics, not an independent accuracy estimate for transitions
or a newly verified accuracy assessment of aligned_v4.

Agriculture/barren test support is 1, 0, 1, 0 and 2; water support is 1, 1, 0,
1 and 0. Producer's accuracy for those singleton observations is 0 in several
years. Vegetation PA in 2020 is 0.1667 with support 6; built-up PA in 2025 is
0.5714 with support 7. These weaknesses directly limit confidence in apparent
class conversions and large built-up changes. Small apparent changes can also
reflect classification uncertainty.

All current labels are Landsat spectral-threshold labels. They do not provide
independent external validation, and spatially separated evaluation does not
remove that source circularity. Bare soil/roofs and vegetation/cropland are known
confusions. No confidence intervals, error-adjusted areas or causal explanations
are inferred from the matrices.

Exact map-source season/execution provenance, independent consumer access,
formal team grid acceptance and Parth's interpretation review remain pending.
Pulkit's referenced plan/source-links ZIP was not available in the attachment
or repository; the explicit implementation request and shared references were
used. **Hotspots, persistence and final report assembly are unfinished and were
not implemented in this phase.**

# Phase 3 — annual surface-heat hotspots and persistence

**Implementation:** Dayal Gupta, continuing Pulkit Pandey's assigned workstream.
The preceding transition section records Phase 2's scope/results. This addition
records the completed thermal-only Phase 3. Phase 4 overlays, 600 m spatial
sensitivity, final map layouts and report assembly remain unfinished.

## Temperature inputs and cell aggregation

Five Navya `env_YYYY` products were selected explicitly through her manifest,
`scope=final,version=final`, from the EE `thermal/final/v1` namespace. The named
`lst_c` band is Celsius. Native-grid consumer extracts preserve original Float32
values, nodata -9999 and the independent thermal mask; no Dayal temperature band
was substituted. The full CRS, affine, bounds and dimensions match Dayal's
delivered 30 m grid. The fixed 12,211 canonical 300 m squares and IDs from
Phase 1 are reused, with its eligible in-AOI pixel-centre denominator.

Celsius units are supported by the manifest, producer derivation (one kelvin-to-
Celsius subtraction) and actual source values. Asset metadata does not retain
unit/season/execution properties, so this is not independent temperature
calibration or proof of the exact historical execution. Published source season
is January–April; Landsat 5 is used for 2005/2010, Landsat 8 for 2015/2020 and
Landsat 9 only for 2025. This remains distinct from Dayal's imagery workflow.

Each cell mean uses only finite, unmasked LST observations other than -9999.
Coverage is valid eligible pixels divided by eligible in-AOI pixels; >=50%
retains a cell. Celsius is retained for reporting; eligible finite means become
`mean_k=mean_c+273.15` for the specified positive-valued Gi* input. Nodata and
missing means are never shifted. Optical/joint masks are not applied to LST.

## Gi* inference

Each year's eligible cells define its own Queen graph, with IDs and neighbour
lists sorted explicitly. Islands are excluded and logged before graph rebuilding.
Binary weights and `esda.G_Local(star=True, transform='B')` give unit self
weight exactly once. An analytical-only call and independent binary-sum formula
verify self-inclusion and the observed statistic. The installed esda 2.10
randomizer extracts self weights before mutating its sparse-cache diagonal;
validation uses a pristine self-inclusive graph rather than relying on that
post-randomization cache. Disconnected components share the stated annual null
population and testing family, and are reported explicitly.

The primary run uses seed 42, B=999 conditional randomizations, n_jobs=1 and
single-thread numerical execution. Simulations have verified `(B,n)` orientation.
For heating, p is computed from actual simulations as
`(1+count(simulated Gi* >= observed Gs))/(B+1)`. The library's default permutation
p-value is not substituted. `z` is the library's **analytical `Zs`**, checked
against an independent formula; permutation `z_sim` is not used. BH correction
is applied separately to all valid tested statistics in each year. Hotspots
require **z>0 and q_bh<=0.05**. Undefined/untested cells retain null flags.

## Observed annual results and permutation sensitivity

Every full-study year has **12,211 coverage-eligible, tested cells**, no islands,
one connected component and zero coverage/inference exclusions. Missing pixels
within a retained cell remain excluded from its mean. All annual status rows are
preserved, including explicit non-hotspot flags only for valid tested cells.

| Year | Tested | Hot, primary B=999 | Hot, sensitivity B=4999 | Changed annual labels |
|---|---:|---:|---:|---:|
| 2005 | 12,211 | 1,467 | 1,580 | 117 |
| 2010 | 12,211 | 1,507 | 1,883 | 384 |
| 2015 | 12,211 | 1,733 | 1,880 | 151 |
| 2020 | 12,211 | 1,555 | 1,809 | 254 |
| 2025 | 12,211 | 1,815 | 1,817 | 64 |

Before inspecting real results, B=4999/seed42 was selected as a bounded
whole-year sensitivity for all five years. Inputs, means, analytical scores,
ordered populations and annual graphs are identical between runs. Saved sample
vectors confirm the initial 999 permutations are also identical prefixes.
At B=999 the p floor is .001; with 12,211 tests it can pass BH at rank 245 or
above. B=4999 lowers the floor to .0002 and that rank to 49. The observed label
differences show **material sensitivity to permutation resolution and Monte
Carlo variability**; primary labels are not claimed stable. The higher run is
reported separately, not selected cell-by-cell to manufacture significance.

The real 2020 pilot used the documented global r100/c300, 500×400-source-pixel
window. All 2000 global cells were tested and 169 were hot at B=999. This is a
separate spatial domain and testing family, not the final 2020 inference.

## Five-year persistence

Primary persistence requires eligibility and a valid hotspot test in all five
years. Hot in >=3 of those five years is persistent. Any missing or untested
year makes persistence undefined; such observations are not counted as confirmed
non-hotspot years. Eligibility, tested and hotspot year counts are separate.

At B=999, **970 cells are persistent, 11,241 nonpersistent and 0 undefined**.
All 12,211 cells have five eligible and five tested years. At B=4999, **1,162
are persistent and 11,049 nonpersistent**, with no undefined cells. **204** cell
persistence labels differ between runs (198 gain and 6 lose persistent status).
This uncertainty must accompany any later map or overlay.

For example, `r000_c107` is eligible/tested in all five years and is hot in
2010, 2015 and 2025 under the primary run, giving 3/5 and `persistent=True`.
All persistence records were checked independently against their five annual
rows. The single-year pilot's 2000 persistence flags remain null because four
target years are missing.

## Validation, provenance and limitations

Real pilot validation passed before the full-study run. Independent raw-pixel
checks verify one interior and one boundary cell per full year, their eligible/
valid counts, Celsius mean and Kelvin input. Queen neighbours, self exactly once,
observed Gi*, analytical z, actual-simulation upper-tail p and independent SciPy
BH adjustments reconcile. Both GeoPackages were reopened with exact canonical
geometry, unique cell/year keys, field/null values, annual totals and persistence
counts checked. Primary and higher-permutation results both passed.

There are **121 passing Python tests**, including **14 focused synthetic
hotspot tests**, plus existing JavaScript checks. Synthetic hot-cluster tests
check direction and order invariance; they are software checks, not scientific
hotspot evidence. Expected library warnings on synthetic zero-variance and
disconnected cases accompany explicit untested/component assertions.

Exact versioned outputs are in
[`results/change/phase3/final/v1/`](../../results/change/phase3/final/v1/run.json),
with the higher-permutation run under `sensitivity/b4999/v1`. Both contain
annual/persistence GeoPackages, complete status CSVs, coverage/significance
summaries, exclusions, graph order/neighbours, example simulations, source audit,
software/seed/config records and exact producing-code snapshots. The code remains
uncommitted; baseline HEAD is recorded separately rather than inventing a
producing commit. See [`Phase 3 validation`](../../results/change/phase3/validation.md).

These are clear-sky daytime **land-surface** heat patterns, not air temperature,
health exposure or causal effects of urban development. Sensors, acquisition
counts, clouds and source seasons differ; cross-year comparability and
classification of marginal significance remain limited. The specified binary
Queen graph and annual conditional-randomization/BH choices define these results;
alternative spatial scales and transition overlays remain Phase 4. Formal team
grid/denominator acceptance, independent Navya access/review, exact producer
execution provenance and missing Pulkit plan/source-links ZIP references remain
pending. No external review, publication or approval is claimed.
