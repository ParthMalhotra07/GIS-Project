# Upstream input findings for Dayal and Parth

Prepared locally by Dayal Gupta on 2026-11-27 for Pulkit's Phase 1 workstream.
Existing contributions retain their authorship. No messages were sent and no
producer manifest, configuration, raster or table was changed.

## Audit result

36 producer manifest rows were audited, including historical rejected versions:

| Category | Rows | What was verified |
|---|---:|---|
| Verified and compatible | 24 | 14 Dayal local TIFFs plus EE metadata; 5 Parth aligned_v4 and 5 Navya environmental EE assets |
| Verified but incompatible | 12 | 2 rejected Dayal pilot v1 assets and 10 Parth aligned_v2/v3 assets |
| Declared ready but inaccessible/unverified | 0 product rows | The 10 downstream **Drive TIFF copies** remain unreopened even though their EE assets are verified |
| Pending or missing | 0 product rows | All manifest assets could be reopened under Dayal's credentials; consumer access remains untested |

The distinction between EE and TIFF verification is essential. The
[`CSV audit`](../../results/change/phase1/input_audit.csv) records levels and
limitations; the JSON retains metadata, all six coefficients, dimensions,
bounds, band order/type, local nodata/masks/full values, EE downstream masks,
sentinel counts and LULC code histograms. Dayal's 14 files also match producer
release SHA256 records and declared run versions/commits. Source commits are
traceable declarations for other producers, not proof of their exact execution.

## Dayal

Use final/v1 stack + QA for 2005, 2010, 2015, 2020 and 2025, produced at
`a48154617422ed3832383608d9cc4c753b3574e9`, and accepted pilot/v2 for 2015/2020.
They match the full grid or exact declared pilot window, respectively. Stack
bands are Float32, nodata -9999, in the seven-band contract order. QA is UInt16,
no nodata tag, with per-raster masks and valid zero observation counts.

Rejected 2020 pilot/v1 assets reopen at west origin **785610**, width **401**,
height 500. Required origin is **785640**, width **400**. Actual bounds are
`[785610,1415340,797640,1430340]` instead of
`[785640,1415340,797640,1430340]`. Preserve historical records; consumers must
select pilot/v2. The already delivered v2 supersedes this failure, so no
additional export is needed for Phase 1.

The new grid matches the existing full-study centre-mask count **1,202,707**.
Confirm the coverage proposal and independent downstream access rather than
equating a successful producer check with teammate acceptance.

## Parth

All five aligned_v2 and five aligned_v3 maps reopen with the correct affine but
**1099×1119** dimensions. Their bounds are
`[776640,1399770,809610,1433340]`; required bounds are
`[776640,1399740,809640,1433340]` at **1100×1120**. The missing east column and
south row are a full-domain mismatch even though CRS, origin and 30 m scale
match. These releases must stay excluded from this full-grid workflow.

All five **aligned_v4** EE assets match the complete affine/dimensions/bounds,
have a Byte `class_id` band, and observed classes are within 0..4. Treat **0 as
nodata in addition to the EE mask**: the assets expose zero-filled pixels under
nonzero masks. The mask alone is insufficient. No resampling was performed.
Use explicit manifest keys `(lulc,year,final,aligned_v4)` and provide the
corresponding accessible TIFFs if local classification analysis is required.

Parth's manifest records producing commit `c192b14`; the exact map-source
season needs confirmation. Existing exporter source uses January 1 through
April 30 exclusive; Dayal uses April 1 exclusive. Grid compatibility alone does
not resolve this temporal difference. Do not silently substitute a source run.

## Navya and remaining references

Five environmental EE assets match the grid, Float32 type and
`[lst_c,ndvi,ndbi,ndwi]` band order. Fresh full-domain mask/sentinel counts are
in the audit JSON; these counts do **not** use the in-AOI coverage denominator.
Intersect with the canonical eligibility mask. Drive TIFF nodata/mask encoding
is still unverified. Published January–April composites and Landsat 9-only 2025
are different inputs from Dayal's January–March/Landsat 8+9 2025 release.

See [Navya's handoff](handoff_navya.md) for the 46 boundary denominator
differences. Pulkit's referenced ZIP/plan/source-links file was not among the
attachments or found local project references; that reference cross-check remains
pending. No nonexistent link or team approval has been invented.
