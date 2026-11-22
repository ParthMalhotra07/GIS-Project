# Label schema

## File: labels/sites.csv  (collection log — one row per site-year observation)

| Column | Type | Required | Notes |
|---|---|---|---|
| `point_id` | string | ✓ | Stable across years, e.g. `P001`. Same site → same point_id across all years. |
| `lon` | float (WGS84) | ✓ | Decimal degrees, ≥ 4 d.p. |
| `lat` | float (WGS84) | ✓ | Decimal degrees, ≥ 4 d.p. |
| `year` | int | ✓ | Target year: 2005, 2010, 2015, 2020, 2025 |
| `class_id` | int | ✓ | 1=built-up, 2=vegetation, 3=agriculture/barren, 4=water |
| `source` | string | ✓ | `google_earth_pro`, `worldcover_2020`, `sentinel2_composite`, `field_visit` |
| `ref_date` | string ISO8601 | ✓ | Date of the reference imagery used: `YYYY-MM-DD` |
| `block_id` | string | ✓ | Spatial block assigned to this site: `BLK_01` … `BLK_nn`. All years for one site share one block. |
| `sector` | int | ✓ | 1–4 (NW, NE, SW, SE quadrant of AOI). Observer's assigned sector. |
| `observer` | string | ✓ | Name/initials of the person who visually inspected: `parth`, `dayal`, `navya`, `pulkit` |
| `confidence` | int | ✓ | 1=low (mixed pixel), 2=medium, 3=high (clear homogeneous patch) |
| `notes` | string | — | Optional: mixed pixel, cloud cover, boundary ambiguity |

## File: labels/review.csv  (agent-generated QA flags, human must action)

| Column | Notes |
|---|---|
| `point_id` | |
| `year` | |
| `flag` | `missing_date`, `duplicate`, `low_confidence`, `class_absent`, `block_absent`, `no_evidence` |
| `detail` | Human-readable explanation |
| `resolved` | `yes` / `no` / blank |

## File: labels/labels.csv  (frozen reviewed records used for modelling)

Same columns as `sites.csv`. Created by `prepare_labels.py` after human review. This file is **frozen before any test metrics are computed**.

## File: labels/split.csv  (block-level train/test assignment)

| Column | Notes |
|---|---|
| `point_id` | |
| `year` | |
| `block_id` | |
| `split` | `train` or `test` |

Split is 70% train / 30% test by block, seed 42. Whole blocks go to one split (never split within a block).

## Spatial block design

Blocks are ≥ 500 m × 500 m (roughly 16 × 16 Landsat pixels) so blocks are always larger than a single sample point. Assign block IDs before collecting points to ensure spatial stratification is independent of class distribution.

## Class guidance for field interpreters

| class_id | Label | Include | Exclude |
|---|---|---|---|
| 1 | built-up | Rooftops, concrete roads, industrial sheds, dense settlement | Bare soil, dry fields |
| 2 | vegetation | Forest, plantation, dense scrub, grass in parks | Sparse shrubs in fields, fallow |
| 3 | agriculture/barren | Active fields, fallow land, exposed bare earth | Built-up impervious, water bodies |
| 4 | water | Lakes, ponds, quarry water, canals | Wet soil near water edge |

> **Never copy a 2020 label into 2005 without independent dated imagery evidence.**  
> Historical imagery source must be recorded in `ref_date` and `source`.

## Sector assignment

| Sector | Observer | Description |
|---|---|---|
| 1 (NW) | Parth | North-west quadrant of AOI |
| 2 (NE) | Dayal | North-east quadrant of AOI |
| 3 (SW) | Navya | South-west quadrant of AOI |
| 4 (SE) | Pulkit | South-east quadrant of AOI |

Each observer labels their sector across **all five years**.

## Daily tracking

Run `prepare_labels.py --report` to get per-class/year counts and flag absent cells.  
Target: ≥ 10 verified sites per class per year before model pilot; aim for 50 as final.
