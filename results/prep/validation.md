# Phase 1 validation record — 2026-11-26

**Outcome: real delivery blocked; Phase 1 success condition is not met.**

## Checks actually performed

- Read applicable repository/ancestor instructions (none found), README,
  full common-guide and Dayal-plan text, Dayal ZIP links/start prompt as references,
  Navya blocker screenshot (visually), config/manifests/gee/tests/report files,
  Parth's actual compositing/export implementations and current export records.
  Rendered reference PDFs; inspected the Dayal phase-contract page visually.
- Initial working tree clean, main and fetched origin/main at
  `ad381ebbe1946b52eecd29fbe6624245bd59eb8a`. Remote authenticated read succeeded.
- Official Earth Engine CLI OAuth succeeded after using the installed trusted CA
  bundle. No credentials or auth codes are stored in Git or this record.
- **Real API access test failed**: initialization of
  `gis-landcover-bengaluru-515517` denied for missing `serviceusage.services.use`.
  Exact response and UTC check timestamp: `results/prep/access.json`.
  Browser existing-project picker did not expose this candidate project.
- No team asset root, asset ACL, write permission or Navya consumer access could
  be verified. Existing EE tasks/outputs could not be inventoried under this
  project because initialization itself failed. No new export was submitted.
- No accessible Parth real TIFF: all affine metadata and compatibility remain
  unverified. Drive manifest/task status was not accepted as reopening evidence.

## Offline and synthetic checks

Commands executed in repository virtual environment:

```
.venv/bin/python -m pytest tests/ -q
node --check gee/prep/build_stack.js
node tests/prep/test_build_stack.cjs
.venv/bin/python -m compileall -q gee/prep
git diff --check
```

Final suite: **49 passed**, including 18 Dayal tests and 31 existing tests.
Node syntax and scalar-mask tests passed. Python compilation and whitespace
checks passed. Dependency versions: `results/prep/environment.txt`.

Dayal checks exercise actual JS/Python masking/scaling functions with synthetic
observations; distinguish clouds from water; reject fill/saturation before
scaling; retain optical observations during thermal gaps; count optical/thermal
observations separately; fail empty/overflow collections; verify AOI and pilot
integer windows; reopen synthetic TIFFs and enforce band order, units, type,
nodata and QA masks; reject a deliberate 15 m affine shift and corrupted QA.
Known optical DN=10000 gives 0.075 reflectance. Thermal DN=45000 gives
302.8109 K. Distinct optical DNs check ordered mapping, not only equal-band values.

An additional **offline official EE API graph test** constructs the adapter and
both export expressions against the installed client algorithm registry, with
mocked transport and no real computation. This exposed and corrected an EE
Element/Image cast issue after copyProperties. It asserts L2SP/date selection,
median/count reducer selection, exact reprojection CRS and all six transform
coefficients, without a scale shortcut. This is API construction evidence,
not an evaluated collection or exported asset.

Grid-derived geometry checks confirm the pilot's 200,000 pixel centers are in
the AOI. This is an eligible denominator only, **not 100% Landsat coverage**.
Fixture images exist only in pytest temporary directories; no synthetic
numbers have been written to the real scene, coverage or sample tables.

## Real evidence deliberately absent

`scenes.csv`, `coverage.csv`, and `samples.csv` contain headers only. There are no
observed acquisition IDs, real pixel samples, real coverage fractions, task IDs,
producing export commits, asset URIs or real TIFFs to report. Pilot manifest
records remain pending; the five existing pending final records are preserved.

After access: run preflight → committed submit → monitor → verify. Inspect actual
roof/vegetation/water candidate samples, confirm consumer access, then promote.
Reopening must compare EE and TIFF CRS, all affine coefficients, bounds, dimensions,
per-band masks, sentinel exclusion, QA counts, values and source metadata.
The CLI implements these checks; they have **not yet run on real exports**.

## Remaining review and agreements

- Parth/project admin: grant authorized producer account Service Usage Consumer
  and EE Resource Writer; confirm registered/enabled project and asset storage;
  supply actual shared root and Navya read permissions.
- Navya: reopen ready pilot inputs after delivery; no acceptance recorded.
- Parth: supply real 2020 TIFF for alignment comparison. Current January–April
  window differs from pilot January–March; no identical-input claim.
- Pulkit: 10×10 source-pixel cell alignment and consistent IDs; full-cell versus
  eligible-in-AOI coverage denominator unresolved. Recommend the written plan's
  eligible-pixel rule. No teammate approval invented.

Handoff and reproducible commands: `gee/prep/README.md`,
`docs/navya_pilot_handoff.md`. No external messages were sent.
