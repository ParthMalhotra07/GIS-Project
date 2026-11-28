# Phase 4 synthesis, scale sensitivity and integrated delivery

**Original workstream:** Pulkit Pandey. **Implementation/integration:** Dayal
Gupta, taking over under the user's instruction. Original Dayal, Parth and Navya
sections remain unchanged; Phases 1–3 are retained as historical verified work.

## Pixel-exact synthesis and denominators

The endpoint footprint uses the accepted AOI centre mask and valid 2005/2025
Parth aligned_v4 class/mask observations. Persistent means definitive five-year
thermal persistence; outside means definitively nonpersistent. Missing,
ineligible or untested persistence is never outside. Exclusions are counted
separately with endpoint missingness first to prevent double counting.

All 16 transitions are counted within each group, including zero entries.
`within_group_fraction` divides a transition by the valid area of its own group.
`share_of_transition_across_definitive_groups` divides by the same transition's
inside-plus-outside total. Zero denominators produce missing values.

At 300 m/B999, persistent endpoint-valid area is **85.3038 km²** (94,782 pixels),
outside area **997.1298 km²** (1,107,922 pixels). There are three missing endpoint
pixels (0.0027 km²), no incomplete/untested/undefined persistence exclusions.
Vegetation→built-up inside counts **2,485 pixels / 2.2365 km²**: **2.6218058%**
of the group's valid area but **3.9944062%** of that transition's total area.
These denominators describe composition and allocation respectively.

| Resolution/group | Valid area km² | Gross gain km² | Gross loss km² | Net built-up km² |
|---|---:|---:|---:|---:|
| 300 m persistent | 85.3038 | 2.2599 | 49.9779 | -47.7180 |
| 300 m nonpersistent | 997.1298 | 54.2763 | 451.3356 | -397.0593 |
| 600 m persistent | 47.4012 | 1.3896 | 26.1666 | -24.7770 |
| 600 m nonpersistent | 1035.0324 | 55.1466 | 475.1469 | -420.0003 |

Inside plus outside reconcile with the Phase 2 algorithm on the restricted
footprint and an independent scalar counter. Here every thermal cell is
definitive, so the restricted footprint also equals the unrestricted 2005–2025
Phase 2 endpoint footprint. This equality is data-specific, not assumed.

## Native-source 600 m sensitivity

The 600 m grid is 20×20 source pixels, anchored at the exact full-study origin,
with `S600_rNNN_cNNN` IDs and source-window metadata. Its 3080 canonical squares
partition all 1,202,707 eligible pixels once without area overlap. Source LST
counts, means, eligibility, binary Queen weights, Kelvin Gi*, upper-tail
permutation p-values, annual BH and persistence are recomputed from raw Navya
LST. No 300 m z/p/q/flag averaging is used.

All 3080 cells are eligible/tested in each year, with no islands or undefined
results. At B999, hotspot cell counts are **256, 202, 378, 264, 408** and
persistence is **137** cells. Counts are not directly comparable to 300 m;
significant-hotspot eligible areas are **89.6769, 69.3090, 135.2007, 90.1845,
141.9795 km²** for 2005–2025.

Tested/eligible area is **1082.4363 km²** at both scales. Primary persistent
eligible area is **85.3056 km²** at 300 m versus **47.4012 km²** at 600 m.
Both use the identical common definitive source-pixel footprint; persistent
overlap is **31.7754 km²** and differing persistence area **69.1560 km²**.
Coverage exclusions therefore do not explain the scale difference here.

B4999/seed42 sensitivity was also run at 600 m with the same configuration.
It yields **188 persistent cells / 64.9566 km²**, versus **1162 cells /
102.6684 km²** at 300 m. Both scale and permutation sensitivity must accompany
interpretation. Full group tables on the common definitive footprint are supplied.

## Verification and isolated reproduction

Nine new focused checks cover known inside/outside counts, unknown persistence,
both denominators, zero groups/transitions, exact 20×20 grouping, global IDs,
partial blocks, alignment, masks and restricted Phase 2 reconciliation. The
complete suite passes **130 Python tests**, plus existing JavaScript checks. The
isolated checkout ran the 128 tests present at its recorded commit; the final
suite adds provenance and shifted-geometry checks.
Independent real checks verify scalar transition counts, area/fractions, raw
600 m LST/coverage and five-year persistence at both scales. Spatial/CSV outputs
reopen and reconcile.

A temporary clean clone at `57a27b2ae43614be10793078b2ab6835e8cefee3` created a
fresh environment and installed 70 pinned distributions. Ten real manifest-bound
consumer TIFFs and sidecars were copied by exact hash; no credentials were
copied. The grid was regenerated, 2015–2020 transitions and 2020 hotspot pilots
actually recomputed, and all compared values/IDs/geometry/statuses matched.
Source checkout status was clean before and after. Frozen verified five-year
annual statistics were reused to recompute persistence and synthesis; full annual
Gi* was not rerun in this isolated step. Actual commands/logs and tolerances are
recorded in `results/change/phase4/reproduction/v1/`.

Two portability/provenance defects were corrected: synthesis now resolves
relocated GIS_DATA_DIR consumer copies while retaining frozen hashes, and new
pilot metadata identifies a real producing commit when source bytes match HEAD.
Historical results and their original snapshots/provenance remain intact.

## Figures, report and review state

The coherent figure atlas has 11 final maps/figures covering AOI/grids, all five
LULC maps, common-footprint class areas, transitions/built-up change, source LST,
annual hotspots, persistence, synthesis, scale/permutation sensitivity and missing
data. Maps retain CRS, scale bars, legends, source/season/coverage notes; class
colours are shared and source temperatures use an unclipped common 20–55°C scale.
Editable SVG text, Python and layout JSON accompany 300-dpi PNG exports. Draft
render inspection corrected overlapping year labels and a legend obscuring data.
The integrated report retains producer attribution and explicitly flags legacy
Navya boundary-mask differences rather than silently harmonising her statistics.

Mapped class changes inherit spectral-label circularity and weak class support.
LST is clear-sky daytime surface temperature, not air temperature. Association
does not establish causality. Exact producer execution/unit/season metadata,
team grid/mask agreement, missing Pulkit reference documents and independent
reviews remain open. This is a reviewable technical package, not an independently
approved submission. No final release tag or external review is invented.
