# Dayal Phase 4 handoff

Use the ten rows in [Dayal's manifest](../manifests/dayal.csv) matching
`scope=final`, `version=v1`, `status=ready`. The delivery key is
`(product, year, scope, version)`. This release was produced at
`a48154617422ed3832383608d9cc4c753b3574e9`.

| Year | Stack and QA asset/file stems | Sensor and scene count | Optical and thermal coverage, each |
|---|---|---|---:|
| 2005 | stack_2005, qa_2005 | Landsat 5 (8) | 1,202,669 / 1,202,707 |
| 2010 | stack_2010, qa_2010 | Landsat 5 (7) | 1,202,673 / 1,202,707 |
| 2015 | stack_2015, qa_2015 | Landsat 8 (4) | 1,202,704 / 1,202,707 |
| 2020 | stack_2020, qa_2020 | Landsat 8 (6) | 1,202,707 / 1,202,707 |
| 2025 | stack_2025, qa_2025 | Landsat 8 (9), Landsat 9 (9) | 1,202,699 / 1,202,707 |

The asset prefix is `projects/gis-landcover-bengaluru-515517/assets/final/v1/`.
GeoTIFFs use the same stems plus `.tif` under `$GIS_DATA_DIR/final/v1/`.
Set `GIS_DATA_DIR` to the directory containing the transferred rasters. The
manifest's `file_uri` records the publisher's local path. Use the
`relative_path` on other machines. GeoTIFF delivery here is local. Earth Engine
is the remote delivery route.

## Grid and data contract

The WGS84 AOI `dayal-bbox-v1` covers 77.55–77.85°E, 12.65–12.95°N.
Both grids are EPSG:32643. Transform order is
`[xScale,xShear,xOrigin,yShear,yScale,yOrigin]`; bounds are west, south, east,
north in metres.

| Grid | Earth Engine affine | Columns × rows | Bounds |
|---|---|---|---|
| DAYAL_32643_30M_BBOX_V1 | [30,0,776640,0,-30,1433340] | 1100 × 1120 | [776640,1399740,809640,1433340] |
| DAYAL_32643_30M_BBOX_V1_PILOT_C300_R100_400X500 | [30,0,785640,0,-30,1430340] | 400 × 500 | [785640,1415340,797640,1430340] |

The pilot is at full-grid column 300, row 100, zero-based. Full-study v1 and
pilot v2 share the January 1 inclusive to April 1 exclusive source window.
The historical 2020 pilot v1 remains rejected for its extra west column.

The stack is Float32 in order `blue,green,red,nir,swir1,swir2,lst_k`. Optical
bands contain scaled reflectance and `lst_k` is kelvin. The stack's TIFF
nodata is -9999. In Earth Engine, use the per-band masks. QA is UInt16 in order
`n_opt,n_temp`. A valid zero inside the AOI means no valid observations. The
final QA TIFF masks the area outside the AOI and has no nodata tag.
`valid_fraction` is the share of eligible centers with both optical and
thermal support. The two independent groups and individual bands are in
[coverage.csv](../results/prep/coverage.csv). Product IDs, sensors and UTC
acquisitions are in [scenes.csv](../results/prep/scenes.csv).

```python
import csv
import os
from pathlib import Path

import rasterio

with open("manifests/dayal.csv", newline="") as source:
    rows = {r["product"]: r for r in csv.DictReader(source)
            if (r["year"], r["scope"], r["version"], r["status"])
            == ("2020", "final", "v1", "ready")}
for product in ("stack", "qa"):
    with rasterio.open(Path(os.environ["GIS_DATA_DIR"]) / rows[product]["relative_path"]) as src:
        print(product, src.crs, src.transform, src.descriptions)
        pixel_masks_preserved = src.read(masked=True)
```

## Audit, reproduction and teammate checks

All five pairs passed the real Phase 4 audit. The
[product audit table](../results/prep/phase4/delivery_audit.csv) gives exact
asset and file references and the checks performed. Use the
[preprocessing README](../gee/prep/README.md) for setup, audit and isolated pilot
reproduction commands. The [validation record](../results/prep/phase4/validation.md)
records the comparison and inherited limitations.

- **Parth:** His five aligned_v4 Earth Engine maps match the full grid exactly.
  Use the first six named stack bands for any work that adopts this delivery.
  Confirm map-source season and provenance before combining temporal results.
- **Navya:** Her five Earth Engine environmental rasters match the full grid.
  Her Python derivation converted real Dayal kelvin inputs to Celsius once
  during this audit. Existing published environmental outputs were produced with
  a separate January–April source workflow and Landsat 9 only in 2025. Confirm
  an explicit input release before switching results to these stacks.
- **Pulkit and Navya:** Navya's tables use zero-based `rNNN_cNNN` IDs and a
  50% in-AOI denominator. Pulkit's cell geometry and sign-off are pending.
  Compare his geometries with the grid-based 112 × 110 lattice of 300 m cells
  anchored at (776640, 1433340). Reconcile the 46 boundary cells per year whose
  eligible counts differ before sharing a retention rule. Use a single agreed
  pixel-center mask for the denominator.

Teammates should run [the Code Editor read check](../gee/prep/check_final_consumer.js)
under their own authorized accounts. Phase 4 Earth Engine operations used
Dayal's credentials. Teammate access and acceptance remain pending.
