# Phase 2 handoff for Parth review and Phase 3 consumption

Prepared locally by **Dayal Gupta**, implementing Pulkit Pandey's assigned
workstream on 2026-11-27. No message or asset has been published externally.

## Verified release

Run **`phase2-final-v1`**, directory **`results/change/phase2/final/v1/`**:

- `transitions.csv`: all 80 rows (5 comparisons × 16 ordered combinations).
- `class_area.csv`: 40 pairwise marginal rows plus 20 common-footprint trend rows.
- `builtup_change.csv`, `comparison_coverage.csv`: five rows each.
- `validation.csv`, `validation_summary.json`: reconciliations and reopened status.
- `input_audit.json`, `run.json`, `source_snapshot/`: exact source bindings,
  software/command/config records and the uncommitted producing code snapshot.

Sources are the five exact `lulc,year,final,aligned_v4` rows in Parth's manifest,
asset prefix `projects/gis-landcover-bengaluru-515517/assets/final/aligned_v4/`.
Consumer TIFFs are at
`$GIS_DATA_DIR/consumers/pulkit/lulc/aligned_v4/lulc_YYYY.tif` with source sidecars.
These are verified copies of EE pixels/masks; Parth's Drive TIFF encoding remains
separately unverified. The source commit `c192b14` remains a producer declaration,
not independently established execution provenance.

The full-study source grid is `DAYAL_32643_30M_BBOX_V1`, AOI `dayal-bbox-v1`,
EPSG:32643, EE affine `[30,0,776640,0,-30,1433340]`, 1100×1120. Do not use
aligned_v2/v3 or local pilot grids for these full-study totals.

## Review totals

| Pair | Pair-valid pixels | Excluded pixels | Mapped change pixels | Net built-up km² |
|---|---:|---:|---:|---:|
| 2005→2010 | 1,202,702 | 5 | 338,711 | -113.2470 |
| 2010→2015 | 1,202,702 | 5 | 381,025 | -174.0825 |
| 2015→2020 | 1,202,707 | 0 | 397,301 | 248.1876 |
| 2020→2025 | 1,202,704 | 3 | 564,715 | -405.6372 |
| 2005→2025 | 1,202,704 | 3 | 670,847 | -444.7773 |

Eligible: 1,202,707 centres, 1082.4363 km². Common across every year:
1,202,699 centres, 1082.4291 km², fraction 0.9999933483383734. Pairwise valid
fractions are recorded to full precision in the coverage CSV. No 300 m 50%
retention rule was applied to full-pixel transitions.

Parth: review the original pixel maps and these class marginals, especially the
large mapped losses, zero class-3 area in 2010, zero mapped water in 2015/2025,
and the weak/absent class test support. Confirm the exact source-season and
execution provenance. Mathematically reconciled counts are not evidence that
the large changes occurred on the ground. No transition counts were corrected
using unsupported classification-error assumptions.

## Phase 3 contract

Resolve inputs through `run.json`'s exact `input_references`, then check its file
hashes and alignment. Pair mask = eligible AND valid class/mask in both years;
trend mask = eligible AND valid class/mask in every target year. Class 0 is
missing even if its EE/source mask is nonzero. Unexpected exposed codes must
raise, not become missing. Pixel area is 900 m²; integer counts are primary.
Use `mask_basis` explicitly when joining tables. Source-year scopes are final;
pilot evidence uses an aligned window from those same final products.

```bash
.venv/bin/python -m analysis.change.transitions validate --output results/change/phase2/final/v1
```

Actual pilot evidence: `results/change/phase2/pilot/v1/pilot_independent_check.json`.
All five final comparisons and common summaries have been generated, reopened
and reconciled. See `results/change/phase2/validation.md` for commands and test
logs. Independent Parth/consumer review is **pending**; hotspot/persistence work
has not begun. Retain the Phase 1 boundary-agreement gap for later cell analyses.
