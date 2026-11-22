# Land Cover Classification — Field Interpreter Reference Guide
## For Google Earth Pro and Sentinel-2 / Landsat Visual Interpretation

**Project:** Electronic City–Anekal, Bengaluru LULC  
**Author:** Parth Malhotra (BT2024197)  
**Updated:** 2026-11-22

---

## Quick reference: 4-class system

| Class | Code | Colour (map) | Key visual cues |
|---|---|---|---|
| **Built-up** | 1 | Red `#e31a1c` | Bright grey/white rooftops, roads, industrial sheds, dense settlement patterns |
| **Vegetation** | 2 | Green `#33a02c` | Dark green, textured canopy; parks, forest patches, plantations |
| **Agriculture/Barren** | 3 | Orange `#ff7f00` | Regular field patterns (active crop) or exposed tan/brown soil (fallow, quarry overburden) |
| **Water** | 4 | Blue `#1f78b4` | Dark, flat, low reflectance; ponds, lakes, quarry water, canals |

---

## Class-by-class visual guide

### Class 1 — Built-up

**Include:**
- Dense housing clusters with visible rooftops
- Industrial estate sheds (Electronic City)
- Concrete roads and roundabouts
- Multi-storey buildings with flat roofs

**Exclude:**
- Bare construction sites with exposed soil (→ class 3)
- Quarry overburden (→ class 3)
- Sparse semi-urban areas with >50% vegetation cover (→ class 2 or mixed — skip)

**Common confusion:** Bare soil and bright rooftops look similar in SWIR. Use Google Earth 3D view or shadow patterns to confirm rooftops.

---

### Class 2 — Vegetation

**Include:**
- Forest / tree plantations (Bannerghatta Road corridor)
- Scrub and shrubland with closed canopy
- Parks and urban green spaces with tree cover
- Grass and grassland (not agricultural fields)

**Exclude:**
- Agricultural fields with standing crop (→ class 3)
- Sparse shrubs in open dry fields (→ class 3)
- Narrow road-side trees (< 30 m patch — skip as mixed pixel)

---

### Class 3 — Agriculture / Barren

**Include:**
- Active croplands (irrigated or rain-fed; include standing crop)
- Fallow fields (bare soil, often with field boundaries visible)
- Quarry overburden / construction material stockpiles
- Sandy riverbeds and exposed soil

**Exclude:**
- Sealed roads and rooftops (→ class 1)
- Water-logged fields (if open water is visible → class 4)

**Note:** Class 3 combines two land covers to meet sample support requirements. If your site is clearly agriculture, note it in the `notes` field.

---

### Class 4 — Water

**Include:**
- Bellandur Lake, Varthur Lake and their connected channels
- Quarry water bodies
- Irrigation tanks and farm ponds

**Exclude:**
- Wet soil around water edges (< 30 m patch — skip)
- Cloud shadow (looks dark but has texture — skip)

**Historical note:** Many water bodies in this corridor have shrunk or been encroached. Use Google Earth historical imagery for pre-2015 dates. Record the exact imagery date in `ref_date`.

---

## Sector map

The AOI (77.55–77.85 E, 12.65–12.95 N) is divided into four sectors:

```
         NW (Sector 1)   |   NE (Sector 2)
         Parth            |   Dayal
         ─────────────────┼─────────────────
         SW (Sector 3)   |   SE (Sector 4)
         Navya            |   Pulkit
```

**Sector boundaries (approximate):**
- NW: lon 77.55–77.70, lat 12.80–12.95
- NE: lon 77.70–77.85, lat 12.80–12.95
- SW: lon 77.55–77.70, lat 12.65–12.80
- SE: lon 77.70–77.85, lat 12.65–12.80

Label **only your assigned sector** unless a teammate asks for coverage support. Record your name in `observer`.

---

## Block assignment

Before collecting points, overlay a 0.05° × 0.05° (~5 km) block grid on your sector.  
Assign the `block_id` for each site using the grid cell that contains its coordinates.  
Example: `BLK_7765_1280` for lon≈77.65, lat≈12.80.

This ensures the train/test split operates on spatially contiguous chunks, not random individual pixels.

---

## Imagery sources by year

| Target year | Recommended imagery | Date range to use | Notes |
|---|---|---|---|
| 2025 | Sentinel-2 or Google Earth current | 2025-01-01 to 2025-04-30 | Cloud-free dry season |
| 2020 | Sentinel-2 or Google Earth | 2020-01-01 to 2020-04-30 | Cross-check with WorldCover 2020 |
| 2015 | Landsat 8 or Google Earth | 2015-01-01 to 2015-04-30 | |
| 2010 | Landsat 5 or Google Earth historical | 2010-01-01 to 2010-04-30 | Older archive; check date in GE |
| 2005 | Landsat 5 or Google Earth historical | 2005-01-01 to 2005-04-30 | Archive may be sparse — record `source` carefully |

**Always record `ref_date` as the actual date of the image you visually inspected, not the target year.**

---

## Data entry checklist

Before saving a row to `sites.csv`:

- [ ] `point_id` assigned (stable, e.g. `P001`; reuse across years for same physical site)
- [ ] `lon` / `lat` confirmed in WGS84; ≥ 4 decimal places
- [ ] `year` matches the target analysis year (2005/2010/2015/2020/2025)
- [ ] `class_id` verified with the class guide above
- [ ] `source` recorded (e.g. `google_earth_pro`, `sentinel2_composite`)
- [ ] `ref_date` is the actual imagery date in ISO format (YYYY-MM-DD)
- [ ] `block_id` assigned from the 0.05° grid
- [ ] `sector` matches your assigned sector (1–4)
- [ ] `observer` is your name/initials
- [ ] `confidence` is 2 or 3 (skip confidence=1 mixed pixels)
- [ ] Site is a **homogeneous 30 m patch** (skip boundary areas)
- [ ] Different years for the same site have **independent evidence**

---

## Common mistakes to avoid

1. **Copying labels across years without dated evidence** — this inflates accuracy artificially. Each year-row must have its own `ref_date`.
2. **Placing points on edges** — 30 m Landsat pixels blur boundaries. Keep points ≥ 60 m from class boundaries.
3. **Cloud shadow confusion** — dark areas in imagery may be cloud shadow, not water. Check texture and shape.
4. **Historical imagery date gaps** — Google Earth historical archive has variable coverage. If no imagery is available for a year ± 2 years, mark the site as SKIP for that year.
5. **Mixed pixels in urban fringe** — the Electronic City fringe mixes built-up and vegetation. Skip rather than guess.

---

## Daily tracking target

| Day | Target |
|---|---|
| Phase 1 start | ≥10 sites per class per year (40 total per year minimum) |
| Model pilot | ≥20 sites per class per year |
| Full run | ≥50 sites per class per year (planning target) |

Run `python gee/lulc/prepare_labels.py --report` to get daily counts and absent-class flags.
