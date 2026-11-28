# Phase 3 — real annual Gi* and persistence validation

Implemented by **Dayal Gupta** for **Pulkit Pandey's** original workstream.
Producer contributions and preceding phase results retain their attribution.

## Baseline and prerequisite verification

Branch: `codex/dayal-pulkit-phase3-hotspots`, created without changing files from
the Phase 2 branch at baseline `4eaf646388b9dde041b6122fa676e2cb38917ab6`.
Existing Phase 1/2 work was uncommitted; its file hashes and producer-file hashes
were recorded before changes in [`preflight.json`](preflight.json). No applicable
AGENTS.md was found. Remote main/branch heads were read; no reset, clean, merge,
push, tag or publication was performed.

The shared guide, project README, configurations, producer manifests, Phase 1
grid code/evidence, Phase 2 input/provenance records, existing change code/tests
and Navya's thermal methods/limitations were inspected. Pulkit's referenced
plan/source-links ZIP is still unavailable; only the implementation request was
attached. No embedded prompt or missing reference content was executed/invented.

Phase 1's actual grid was reopened and revalidated: 12,211 valid unique cells,
zero area overlap and exact partition of 1,202,707 eligible centres. Phase 2's
persisted five comparisons also revalidated, but transition results were not
used to compute heat hotspots. Consumer/team acceptance remains a separate gap.

## Real input audit and unit contract

All five `env,year,final,final` rows in Navya's manifest resolve to real EE
assets under `thermal/final/v1`. Exact full-study metadata is EPSG:32643,
EE affine `[30,0,776640,0,-30,1433340]`, 1100×1120, bounds
`[776640,1399740,809640,1433340]`. All six coefficients, bands and dimensions
were reopened before download. `lst_c` is selected by identity, not a guessed
band index. The manifest's version `final` is distinct from the URI's `v1`.

Actual authorised native-grid consumer extracts are:

`/Users/dayalgupta/Desktop/GIS-Project/GIS_DATA_DIR/consumers/pulkit/thermal/final/env_YYYY_lst_c.tif`.

The environment had no `GIS_DATA_DIR` setting, so the documented local fallback
was used. Each Float32 single-band extract has an internal independent source
thermal mask, -9999 nodata and a source sidecar binding manifest row/hash,
asset metadata and TIFF bytes. All five TIFFs reopened, with masks and nonfinite
values honoured. Producer four-band files and Drive TIFFs were not overwritten
or substituted. No Dayal temperature data, thumbnails or rendered maps were used.

Celsius is verified at the declared producer contract and derivation level:
the named band is `lst_c`, manifest units are `degC`, and Navya's committed
derivation subtracts 273.15 once. Actual finite values are consistent with this
contract (approximately 20–52°C across the inputs). The EE assets retain only
system metadata, so their absent unit/season/execution properties cannot be
independently verified from those properties. No external temperature calibration
or exact producer-execution provenance is claimed. Consumer units are assigned
from that declared contract and conflicts are rejected. No Celsius conversion
is applied to the source; only valid eligible cell means receive +273.15 for Gi*.

Navya's published source season is January 1 through May 1 exclusive, with
Landsat 5 in 2005/2010, Landsat 8 in 2015/2020 and Landsat 9 only in 2025.
The declared producing commit is `56736fa`. These differ from Dayal's imagery
source season/sensor choices and were not silently relabelled.

Detailed input metadata: [`input_audit.json`](input_audit.json), and an immutable
copy inside each run. Full-domain mask counts are not the in-AOI denominator.

## Installed library and scientific configuration

Installed/validated: libpysal 4.15.1, esda 2.10.0, numba 0.68.1. Exact remaining
versions and code snapshots accompany every run. Official
[G_Local](https://pysal.org/esda/stable/generated/esda.G_Local.html) and
[Queen](https://pysal.org/libpysal/stable/generated/libpysal.weights.Queen.html)
documentation and installed source were checked. API evidence and copied source
are in [`library_api_check.json`](library_api_check.json) and `library_source/`.

Coverage is valid finite unmasked LST / eligible in-AOI source centres, with
>=0.5 retention. Means use valid LST only; optical validity is independent.
Canonical squares and global IDs remain unchanged. Kelvin is the specified
positive Gi* input; Celsius remains the displayed/reported mean.

Annual Queen neighbours/IDs are explicitly sorted. Islands are detected before
self inclusion, logged, removed and the graph rebuilt. The remaining weights
must be binary, symmetric and island-free. Components are logged; the annual
conditional-null population and BH family span all retained components.
Minimum population is four cells. Constant input, zero/undefined variance,
nonfinite statistics, empty/too-small populations and islands produce untested
null inferential flags, not false non-hotspots. These cases are covered by
synthetic tests; none caused a full-study exclusion in the actual data.

Gi*: `transform='B', star=True, seed=42, n_jobs=1`. An analytical-only call
verifies diagonal=1, self exactly once and unit binary weights, then an
independent formula checks observed Gi* and analytical z. Installed esda's
randomizer extracts self weights and subsequently zeroes its sparse-cache
diagonal in place. A pristine analytical graph is preserved for validation;
the conditional kernel's focal self term was inspected directly.

The inference uses `G_Local.Zs` (analytical normal-moment standardization),
never `z_sim`. Actual simulation storage is Float64 `sim[B,n]`, a view of
`rGs[n,B].T`; runtime assertions check shape and shared storage. Heating p-values
are explicitly `(1+count(sim >= observed Gs))/(B+1)` with inclusive ties.
The library's default/folded permutation p-values are not used. BH applies
separately each year to all finite tested statistics, including negative-z cells.
Hot means `z>0 AND q_bh<=0.05`.

## Actual pilot and independent cell checks

```bash
.venv/bin/python -m analysis.change.hotspots run --env-version final --mode pilot --permutations 999 --seed 42 --run-id phase3-pilot-v1 --output results/change/phase3/pilot/v1
```

The real 2020 pilot is the accepted global r100/c300 window, 500 rows × 400
source columns, selecting 2000 unchanged Phase 1 cells. All 2000 are eligible
and tested, with 169 hotspots, no islands and one component. The written
GeoPackages, statuses, p/BH and raw-pixel example passed before full inference.
This is a separate domain and BH family; pilot significance is not final
full-study significance. Its primary five-year persistence is null for all
2000 cells because the other four years were not analysed in that pilot run.

For every full-study year, independent checks reopen an interior and boundary
cell, inverse-project raw pixel centres, verify eligibility/masks/mean Celsius
and its Kelvin input, compare Queen neighbours against global lattice offsets,
check self once, recompute observed Gi*/analytical z, count actual saved sample
permutations, and compare all BH q-values with independent SciPy BH adjustment.

2020 `r056_c003`: 100/100 valid eligible pixels, mean **36.21298816680908°C**,
input **309.36298816680903 K**. Its eight neighbours plus self have unit weights.
Among 999 saved simulations, 975 are >= observed, giving **p=0.976**, **q=1.0**,
analytical **z=-2.005910133202556**, `hot=False`. Boundary `r000_c022` has
**4 eligible pixels**, and validation uses four rather than 100 as denominator.
Actual calculations are retained in each run's `validation_summary.json` and
`samples/YYYY.json`; the review package collects the 2020 case.

## Five annual real results and primary persistence

```bash
.venv/bin/python -m analysis.change.hotspots run --env-version final --mode all --permutations 999 --seed 42 --run-id phase3-final-v1 --output results/change/phase3/final/v1
.venv/bin/python -m analysis.change.hotspots validate --output results/change/phase3/final/v1
```

Every year has 12,211 coverage-eligible/tested cells, zero coverage/inference
exclusions, no islands and one connected component. The underlying eligible
denominator remains 1,202,707 centres / 1082.4363 km². The full lattice's 109
empty cells were already excluded in Phase 1 and are not invented study cells.

| Year | Valid LST pixels | Excluded LST pixels | Tested cells | Hot B999 |
|---|---:|---:|---:|---:|
| 2005 | 1,202,669 | 38 | 12,211 | 1,467 |
| 2010 | 1,202,673 | 34 | 12,211 | 1,507 |
| 2015 | 1,202,707 | 0 | 12,211 | 1,733 |
| 2020 | 1,202,707 | 0 | 12,211 | 1,555 |
| 2025 | 1,202,692 | 15 | 12,211 | 1,815 |

Missing LST pixels remain excluded from means even when a cell passes coverage.
Pixel/cell coverage details are in
[`review/v1/coverage_summary.csv`](review/v1/coverage_summary.csv).

Primary persistence requires five eligible AND five valid-tested years, hot in
>=3 of those five. Counts: **970 persistent, 11,241 nonpersistent, 0 undefined**.
Each of the 12,211 cell records is checked against all five annual rows. Example
`r000_c107` is hot in 2010/2015/2025 and tested/eligible in every year, thus 3/5.
Other missing/untested scenarios retain null, as independently tested.

## Permutation-resolution sensitivity

The plan [`permutation_plan.json`](permutation_plan.json) was fixed **before
any real pilot/annual Gi* outputs were inspected**: B999 primary, B4999
whole-year sensitivity, seed42 and the same thresholds/populations. The host has
8 GiB RAM. One annual simulation array is bounded to 512 MiB; actual arrays
contain 97,590,312 bytes at B999 and 488,342,312 bytes at B4999. They are released
after upper-tail counts and a single sample vector are saved. BLAS/Numba/OpenMP
thread settings and n_jobs are one. No unbounded runs or selective cell reruns
were used. Cross-version/hardware bitwise identity is not assumed.

At m=12,211, the primary p floor .001 can satisfy BH only at rank >=245;
the higher-B floor .0002 lowers this to rank >=49. Many observed p-values reach
the primary floor, so sensitivity is material rather than merely theoretical.

```bash
.venv/bin/python -m analysis.change.hotspots run --env-version final --mode all --permutations 4999 --seed 42 --run-id phase3-sensitivity-b4999-v1 --output results/change/phase3/sensitivity/b4999/v1
.venv/bin/python -m analysis.change.hotspots validate --output results/change/phase3/sensitivity/b4999/v1
.venv/bin/python -m analysis.change.compare_hotspot_permutations --primary results/change/phase3/final/v1 --sensitivity results/change/phase3/sensitivity/b4999/v1 --output results/change/phase3/permutation_comparison/v1
```

All higher-B outputs reopened and validated. Mean temperatures, coverage, tested
IDs, analytical scores and neighbour graphs are identical to primary; saved
sample vectors have identical first-999 prefixes. Both runs remain published
locally in separate versioned directories.

| Year | Hot B999 | Hot B4999 | Gain | Loss | Changed labels |
|---|---:|---:|---:|---:|---:|
| 2005 | 1,467 | 1,580 | 115 | 2 | 117 |
| 2010 | 1,507 | 1,883 | 380 | 4 | 384 |
| 2015 | 1,733 | 1,880 | 149 | 2 | 151 |
| 2020 | 1,555 | 1,809 | 254 | 0 | 254 |
| 2025 | 1,815 | 1,817 | 33 | 31 | 64 |

Higher-B persistence: **1162 persistent / 11049 nonpersistent / 0 undefined**.
**204** primary persistence labels change (198 become persistent, six lose it).
See [`permutation_comparison/v1/summary.json`](permutation_comparison/v1/summary.json)
and the complete changed-label CSVs. Do not describe primary labels as stable or
silently promote selected higher-B results. This is permutation sensitivity;
600 m spatial sensitivity remains Phase 4.

## Output reopening and focused tests

Each complete run is staged and its GeoPackages/CSVs reopened before atomic
directory publication. `hotspot_cells.gpkg` preserves every cell/year status
and canonical geometry, with mean_c, Kelvin input, coverage counts/fraction,
analytical z, raw p, q and nullable hot flags. `persistence.gpkg` retains all
cells, separate year counts, status/missing-year information and nullable
persistence. Every key, geometry, field/null value and annual/persistence total
reconciles. Exclusions CSVs contain headers only for these real runs because
there were no cell exclusions. Pilot null persistence survived GeoPackage I/O.

Actual test commands:

```bash
.venv/bin/python -m pytest tests/change/test_hotspots.py -q
MPLCONFIGDIR=/private/tmp/gis-phase3-mpl .venv/bin/python -m pytest tests gee/thermal/tests -q
node tests/prep/test_build_stack.cjs
```

**14 focused hotspot tests and 121 total Python tests passed**; both existing
JavaScript check groups passed. Logs: [`tests_focused.txt`](tests_focused.txt),
[`tests_python.txt`](tests_python.txt), [`tests_javascript.txt`](tests_javascript.txt).
Five expected library warnings arise only in labelled synthetic tests for
zero-variance/full neighbourhoods and disconnected components. Those tests
assert untested null results/component policy rather than hiding the conditions.

Cases cover Celsius/Kelvin, nodata/nonfinite/raster masks, exact 50% and boundary
denominators, below-half and no-data exclusion, Queen corners/self, shuffled
input invariance, islands, disconnected populations, empty/too-small/constant/
undefined inputs, known-simulation inclusive tails, hand-checkable BH, positive-z
flags and 2/5 versus 3/5 or missing/untested persistence. The deterministic hot
cluster checks direction without requiring a randomly significant BH outcome.
Synthetic fixtures are not real scientific findings.

## Provenance, handoff and completion

Run metadata identifies exact input paths/version/hash, grid/AOI/season/units,
coverage and weight/null definitions, simulation orientation, B/seed/threads,
analytical z, annual BH, commands and software. The producing code is still
uncommitted: baseline HEAD is separate, `producing_commit=null` is explicit,
and immutable source snapshots/hashes identify the implementation. No producing
commit or consumer review is fabricated. Separate comparison/review helpers
were added after inference and do not change the original generating code.

`analysis/change/README.md` and `report/sections/pulkit.md` were appended,
preserving original contents. All other inherited and producer files remain
byte-identical to preflight. No source products or producer manifests were
altered to make checks pass.

Navya's local handoff is
[`phase3_handoff_navya.md`](../../../analysis/change/phase3_handoff_navya.md).
Reproduce its JSON/coverage package with:

```bash
.venv/bin/python -m analysis.change.phase3_review --run results/change/phase3/final/v1 --output results/change/phase3/review/v1
```

**Phase 3 technical success condition is met:** five real annual analyses and
primary persistence are generated, reopened and validated, with the required
higher-B sensitivity completed and reported. Remaining limitations include
material permutation-label sensitivity, producer unit/season/execution metadata
limitations, independent Navya access/review, formal team grid/coverage agreement
and missing Pulkit reference documents. These are clear-sky daytime surface
temperature patterns, not air temperature or causal heat effects. No visual
map interpretation, external message, approval, merge or release is claimed.
Phase 4 work remains unimplemented.
