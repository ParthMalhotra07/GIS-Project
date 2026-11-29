# Navya denominator reconciliation: requirement remains open

This addendum corrects the scope of the earlier handoff. Agreement with
`analysis/change/cells.gpkg` established only agreement with that canonical
consumer grid file. It did not resolve Navya's thermal-table discrepancy.
No confirmed AOI, grid, raster product, thermal table or consumer analysis
was changed by this reconciliation.

## Direct comparison of all five real thermal tables

The [summary](navya_denominator_summary.csv) joins the release's
[`cell_eligibility.csv`](../cell_eligibility.csv) directly to all five
`results/thermal/cell_stats_*.csv` files by `cell_id`. Canonical rows omit
zero-eligible cells; absence there means zero. Navya's full 112 × 110 lattice
must contain 12,320 unique cells. Duplicates, out-of-grid IDs and invalid
counts fail the audit rather than being silently combined.

| Year | Canonical eligible pixels | Navya eligible pixels | Net Navya excess | Differing cells |
|---|---:|---:|---:|---:|
| 2005 | 1,202,707 | 1,202,711 | 4 | 46 |
| 2010 | 1,202,707 | 1,202,711 | 4 | 46 |
| 2015 | 1,202,707 | 1,202,711 | 4 | 46 |
| 2020 | 1,202,707 | 1,202,711 | 4 | 46 |
| 2025 | 1,202,707 | 1,202,711 | 4 | 46 |

The same 46 cells differ in each year. The sum of absolute cell-count
differences is 230 per year; the net excess of four does not describe the
larger redistribution between cells. Both tables have 12,211 nonempty cells,
but their membership differs. For example, `r000_c021` is 0 canonical versus
4 Navya; `r000_c022` is 4 versus 10; `r111_c080` is 9 versus 0.

The new [230-row difference table](navya_denominator_differences.csv) exactly
matches the historical Phase 1 difference table for every year/cell/count.
The [machine report](navya_denominator_reconciliation.json) records every
input's SHA-256 and explicitly sets `requirement_complete: false` and
`cause_status: unresolved`.

## Read-only Earth Engine reproduction

The diagnostic copies only the eligibility arithmetic from committed
`gee/thermal/stats.py`: the full aligned fallback lattice, AOI geometry,
constant eligibility image clipped to the AOI, cell/AOI intersections with
1 m tolerance, and the combined unweighted mean/sum reducer. It reads no
new thermal imagery and creates no exports, tasks or assets. An interior
100-pixel control cell guards against incorrect reducer property names.

| Eligibility method | Total | Cells differing from Navya | Cells differing from canonical |
|---|---:|---:|---:|
| Historical default geometry, clip, cell intersection, unweighted reducer | 1,202,711 | 0 | 46 |
| Same path with explicitly nongeodesic AOI | 1,202,706 | 39 | 21 |
| Accepted inverse-centre mask on full aligned cells | 1,202,707 | 46 | 0 |

The historical expression reproduces **every** Navya cell denominator, not
just its total. All five years share this denominator pattern. The canonical
EE expression also reproduces every canonical count. Thus the two eligibility
methods and their mismatch can be reproduced directly.

Changing the geodesic setting alone does not remove the mismatch: 21 cells
still differ from canonical. The exact contributions of geometry conversion,
intersection tolerance and rasterization have not been isolated. The specific
cause remains **unresolved**; do not attribute all 46 cells to geodesics or
to the separate projected-corner approximation (1,202,708; 277 pixel differences).
See the [probe record](legacy_ee_probe.json) and
[all per-case cell counts](legacy_ee_cell_counts.csv).

## Required integration action

The accepted contract remains the canonical 1,202,707 pixel-centre mask.
Navya must use that binary mask and the full aligned cells when regenerating
eligible counts, joint-valid counts and statistics. Changing only the old
denominator column would retain measurements on different pixel support.
This branch preserves the historical tables and leaves their reuse blocked
pending reconciliation and consumer adoption. Class-dependent reruns remain
with Parth and Pulkit after compatible inputs are available.

Reproduce offline with `PYTHONIOENCODING=utf-8 python -m
gee.prep.navya_reconciliation`. Add `--probe-legacy-ee` for the authenticated,
read-only EE diagnostic. Neither path uses rasterio or `earthengine.exe`.

Validation: [148 repository tests](tests_full.txt) pass with the five existing
hotspot-fixture warnings; [18 isolated tests](tests_isolated.txt) pass without
rasterio. The [reproduction log](legacy_probe_log.txt) records all three EE
cases. The original 14 raster products and their pixel checksums are preserved.
