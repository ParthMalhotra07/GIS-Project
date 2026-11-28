# Phase 4 validation and handoff

Dayal Gupta implemented Pulkit Pandey's assigned workstream. Original Dayal,
Parth and Navya contributions and historical records remain attributed and
preserved. Implementation is complete for the available verified products and
is ready for technical review. Independent approval and final publication have
not occurred.

## Prerequisites and repairs

`prerequisites.json` records actual reopened Phase 1–3 checks, not completion
messages. The 300 m grid has 12,211 unique aligned cells, zero overlaps and an
exact partition of 1,202,707 eligible 30 m centres (1082.4363 km²). All five
Phase 2 comparisons reconcile. Phase 3 annual inference and persistence were
reopened against their frozen hashes, raw temperature samples and independent
statistical checks. Historical source snapshots remain intact.

Synthesis input resolution was repaired to respect a relocated `GIS_DATA_DIR`
while retaining exact frozen endpoint hashes. New run provenance now records a
producing commit only when source bytes actually match the committed revision.
Original producer products were not modified.

## Synthesis and exact denominators

The comparison uses valid 2005 AND 2025 classes at eligible source centres,
restricted to cells with five eligible AND five tested thermal years. Persistent
means hot in at least three of those years. Unknown persistence is excluded,
never assigned outside. All 16 class transitions are retained in both groups.

Primary 300 m endpoint-valid group areas are 85.3038 km² inside and 997.1298 km²
outside. Gross built-up gain/loss/net are 2.2599/49.9779/−47.7180 km² inside and
54.2763/451.3356/−397.0593 km² outside. Three missing endpoint pixels (0.0027 km²)
are excluded; no additional thermal/test exclusions occur in these real inputs.

Independent scalar counting checks every group transition against vectorised
counts and restricted Phase 2. For vegetation→built-up inside persistent cells:
2485 pixels × 0.0009 = 2.2365 km²; 2485/94782 = 2.6218058% of that group's
endpoint-valid area, whereas 2485/62212 = 3.9944062% of that transition across
both definitive groups. These are different denominators. Zero denominators
remain missing. Group totals happen to equal unrestricted endpoint Phase 2 here
because every thermal cell is definitive; that equality is not assumed in code.

## Native-grid 600 m sensitivity

The 3080 distinct `S600_` cells group 20×20 source pixels from the same origin.
They partition source centres once and have zero overlap. Both B999 and B4999,
seed42 runs recomputed raw means, eligibility, binary Queen/self Gi*, analytical
Z, explicit inclusive upper-tail simulation p-values and annual BH from source.
Kelvin is used for inference; Celsius for reporting. No 300 m statistics were
averaged. The primary definition remains B999; B4999 is separate sensitivity.

Eligible/tested area is 1082.4363 km² at both scales in every year. Primary annual
hot areas (2005, 2010, 2015, 2020, 2025) are 129.7827, 133.2288, 153.5283,
137.5173, 160.7184 km² at 300 m and 89.6769, 69.3090, 135.2007, 90.1845,
141.9795 km² at 600 m. Primary persistent area is 85.3056 km² (970 cells) versus
47.4012 km² (137 cells); overlapping persistent source area is 31.7754 km².
With B4999, persistent area is 102.6684 versus 64.9566 km². Scale and permutation
sensitivity are material. Common-definitive-footprint tables are included for
both scales and both permutation counts.

## Actual checks

- 130 Python tests passed, with five expected synthetic disconnected/zero-variance
  warnings; existing JavaScript checks passed (`tests_python.txt`,
  `tests_javascript.txt`). Nine Phase 4 checks cover groups, unknowns, zero
  denominators, integer grouping/IDs, shifted alignment, masks, restricted counts
  and accurate provenance.
- `validation_reopened.json` records reopened 600 m grid, annual outputs at both
  B values and synthesis validation. Underlying per-run checks independently
  recompute raw temperature/coverage, observed statistics, simulation p-values,
  SciPy BH, persistence and grouped transition counts. All spatial and tabular
  outputs reopen; keys, geometries, units and nulls are checked.
- The real isolated reproduction at commit
  `57a27b2ae43614be10793078b2ab6835e8cefee3` created a temporary clean clone,
  fresh environment and installed 70 pinned distributions. Its 128 tests passed.
  The full grid was rebuilt, real 2015–2020 transition and 2020 hotspot pilots
  actually recomputed, and all compared values matched. The 2000 hotspot cells
  match means/Z/p/q/flags to absolute tolerance 1e−9; transition counts/areas and
  synthesis match to 1e−12. Source remained clean. Five-year annual statistics
  were hash-verified and reused to recompute persistence/synthesis; a full annual
  Gi* rerun is not claimed for the isolated step. Commands, transferred real
  input hashes, exact windows and logs are under `reproduction/v1/`.

## Figures and integrated report

Eleven 300-dpi PNG figures and editable SVGs are under `maps/phase4/v1/`, with
layout JSON and Python builders. The attributed report is under
`report/integrated/v1/`. Figure manifests bind exports to verified source hashes.
Standalone figure review corrected overlapping labels and an obscuring legend.
The shared 20–55°C temperature display clips no actual values. Final PDF and
figure inspection evidence is in `visual_qa.json`.

## Review instructions and remaining gaps

- Parth: verify the five transition totals, large mapped built-up losses,
  classifier/source season and execution provenance. RF test sets have only 20
  observations/year, weak water/agriculture support and spectral-label circularity;
  the apparent mapped decline is not verified physical urban decline.
- Navya: review raw Celsius aggregation, the single Kelvin conversion, Queen/self
  treatment, simulation upper tail, annual BH, persistence and both sensitivity
  scales. Confirm producer units/season/execution metadata. Legacy Navya tables
  differ by 46 boundary counts/year and are not silently treated as harmonised.
- Another teammate: use the pinned environment and recorded real pilot windows
  to reproduce the analysis; check table/figure/report consistency and attribution.

Formal team grid/mask acceptance, producer provenance confirmation, independent
consumer review and Pulkit's original plan/source-links ZIP remain pending. The
four pasted task specifications were available; missing documents were not
invented. Associations do not establish causality; LST is clear-sky daytime
surface temperature. No external review message has been sent.

## Release notes and proposed publication steps

Changes include all four Pulkit phases implemented by Dayal, verified native-grid
inputs, transitions, annual hotspots, persistence, synthesis, 600 m sensitivity,
editable figure atlas, attributed report and an actual isolated real-data pilot.
`release_inventory.json` supplies exact source/output versions, code commits,
dependencies, hashes and review state. The user's instruction authorises merging
this work into `main`; a final submission release tag is not created.

After the reviewers resolve the listed gaps, inspect the reviewed main commit
and choose an unused tag. Proposed commands (not executed):

```sh
git fetch origin
git switch main
git pull --ff-only origin main
git status --short
git rev-parse HEAD
git tag --list pulkit-gis-v1.0.0
git tag -a pulkit-gis-v1.0.0 -m 'Reviewed Pulkit GIS workstream, implemented by Dayal Gupta'
git push origin pulkit-gis-v1.0.0
```

Only tag the reviewed commit after confirming clean status and that the tag name
is unused. Publish the reviewed report and inventory through the team's chosen
submission channel after approval. No submission approval or final tag is implied
by the authorised main merge.
