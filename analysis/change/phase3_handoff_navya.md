# Phase 3 review package for Navya

Prepared locally by **Dayal Gupta**, taking over **Pulkit Pandey's** assigned
implementation. No external message has been sent.

## Inputs and outputs

Five manifest products: `env,YYYY,final,final` from
`projects/gis-landcover-bengaluru-515517/assets/thermal/final/v1/env_YYYY`.
Consumer LST extracts and provenance:
`$GIS_DATA_DIR/consumers/pulkit/thermal/final/env_YYYY_lst_c.tif` and
`env_YYYY_lst_c.source.json`. Actual producer versions, paths and source metadata
are in `results/change/phase3/input_audit.json`. These are native-grid original
Celsius values and masks; no Dayal temperature band was substituted.

Primary output directory **`results/change/phase3/final/v1/`**:

- `hotspot_cells.gpkg`, layer `hotspot_cells`: every canonical cell/year status.
- `persistence.gpkg`, layer `persistence`: every cell's fixed-five-year result.
- `annual_cells.csv`, `annual_summary.csv`, `excluded_cells.csv`, `persistence.csv`.
- `weights/YYYY.json`, `samples/YYYY.json`, `validation_summary.json`, `run.json`.

Exact publisher paths begin `/Users/dayalgupta/Desktop/GIS-Project/`.
Transfer/checkout-relative paths remain portable; independent consumer access
is untested. Grid: `DAYAL_32643_30M_BBOX_V1_300M_V1`, AOI `dayal-bbox-v1`,
EPSG:32643, source affine `[30,0,776640,0,-30,1433340]`, 1100×1120. Join using
`cell_id`, with `year` for annual rows and grid/version context. Keep full squares.

## One reproducible temperature, neighbour and p/BH check

2020 full-study cell **`r056_c003`**, source rows `[560,570)`, columns `[30,40)`:
100 eligible centres, 100 valid LST pixels, fraction 1.0; mean Celsius
**36.21298816680908**, Gi* input Kelvin **309.36298816680903**. Raw pixels were
independently reopened and inverse-projected for centre inclusion. Boundary
`r000_c022` has only 4 eligible centres; its denominator is 4 rather than 100.

Queen neighbours of the example are:
`r055_c002, r055_c003, r055_c004, r056_c002, r056_c004, r057_c002, r057_c003, r057_c004`.
Gi* includes those eight and **self `r056_c003` exactly once**, all unit weights.
The graph uses binary transformation, seed42, n_jobs1 and B999. The sample
analytical z is **-2.005910133202556**. Its 999 saved simulations contain **975**
values >= observed Gi*, hence `p_upper=(1+975)/1000=0.976`. Annual BH across
12,211 tested cells gives **q=1.0**, so `hot=False`. This is an upper-tail heat
test; the negative analytical z also fails the required positive sign.

See `final/v1/samples/2020.json` for observed Gi* and all 999 simulation values;
`annual_cells.csv` contains the full BH input family. Validation independently
recomputes this p and uses SciPy's BH adjustment for the complete family.
The installed library's default/folded p-values and permutation z-score are not
used. Its internal sparse-cache mutation is audited against a pristine
self-inclusive graph.

## Annual counts and persistence

| Year | Coverage-eligible | Tested | Excluded | Hot B999 | Hot B4999 |
|---|---:|---:|---:|---:|---:|
| 2005 | 12,211 | 12,211 | 0 | 1,467 | 1,580 |
| 2010 | 12,211 | 12,211 | 0 | 1,507 | 1,883 |
| 2015 | 12,211 | 12,211 | 0 | 1,733 | 1,880 |
| 2020 | 12,211 | 12,211 | 0 | 1,555 | 1,809 |
| 2025 | 12,211 | 12,211 | 0 | 1,815 | 1,817 |

Every annual full graph has one component and no islands. The predeclared B4999
sensitivity tests the entire same annual population; it is not a selective
rerun or 600 m spatial sensitivity. Primary persistence is **970**, higher-B
persistence **1162**; **204** persistence labels differ. Treat the difference as
material permutation sensitivity and retain both versions.

Persistence requires five coverage-eligible AND five valid-tested years, hot
in >=3 of five. Missing/untested years produce null, not nonpersistent. Example
`r000_c107` is hot in 2010, 2015 and 2025, and tested/eligible in every year:
3/5, persistent. The primary map has 11,241 nonpersistent and 0 undefined cells;
the real 2020 pilot alone has 2000 undefined persistence records.

## Review and limitations

```bash
.venv/bin/python -m analysis.change.hotspots validate --output results/change/phase3/final/v1
.venv/bin/python -m analysis.change.hotspots validate --output results/change/phase3/sensitivity/b4999/v1
```

The generated `results/change/phase3/review/v1/review.json` and
`coverage_summary.csv` collect exact inputs/outputs and examples. The
`permutation_comparison/v1` directory identifies every changed annual and
persistence label. All outputs reopened and reconciled; 121 Python tests plus
existing JavaScript checks passed. No visual-map interpretation or peer review
is claimed.

Please review the producer-declared Celsius/season provenance, raw-cell example,
denominator and the permutation sensitivity. Asset metadata lacks embedded
unit/season/execution properties; declaration/derivation and actual values
support the contract, not independent calibration. Your January–April composites
and Landsat 9-only 2025 selection remain distinct from Dayal's imagery release.
These are daytime clear-sky surface temperatures, not air temperature or causal
urban heat effects. Formal grid/mask agreement and independent access/review
remain pending. Phase 4 overlays, 600 m sensitivity and final layouts are untouched.
