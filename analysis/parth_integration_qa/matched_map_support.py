"""Reconcile exact-grid LULC map support and transitions from Earth Engine assets.

Uses the Earth Engine Python API and NPY downloads only; does not write or alter
Earth Engine assets. Run from the repository root with Earth Engine access.
"""
import argparse
import csv
import io
import json
from pathlib import Path
from urllib.request import urlopen

import ee
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
PROJECT = "gis-landcover-bengaluru-515517"
GRID = dict(crs="EPSG:32643", crs_transform=[30, 0, 776640, 0, -30, 1433340],
            dimensions=[1100, 1120], format="NPY")
SHAPE = (1120, 1100)
YEARS = (2020, 2025)
VARIANTS = {
    (2020, "primary"): "projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2020",
    (2025, "primary"): "projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2025_primary",
    (2025, "l8_only"): "projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2025_l8_only",
    (2025, "l9_only"): "projects/gis-landcover-bengaluru-515517/assets/final/lulc_v8/lulc_2025_l9_only",
}


def download(image, band):
    info = image.getInfo()
    meta = next((b for b in info["bands"] if b["id"] == band), None)
    if meta is None or (meta["crs"], meta["crs_transform"], meta["dimensions"]) != (
            "EPSG:32643", GRID["crs_transform"], GRID["dimensions"]):
        raise ValueError(f"Unexpected Earth Engine grid/band: {image.get('system:id').getInfo()} {band}")
    selected = image.select(band)
    mask = selected.mask().gt(0).unmask(0, False).rename("valid").toByte()
    values = selected.unmask(0, False).rename("value")
    packed = values.addBands(mask)
    params = {k: v for k, v in GRID.items()}
    url = packed.getDownloadURL(params)
    with urlopen(url, timeout=180) as response:
        data = np.load(io.BytesIO(response.read()), allow_pickle=False)
    if data.shape != SHAPE or set(data.dtype.names or ()) != {"value", "valid"}:
        raise ValueError("Earth Engine NPY did not match the canonical grid")
    return data["value"], data["valid"].astype(bool)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "results/integration/parth_matched_map_support/v1")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Preserving existing output: {args.output}")
    ee.Initialize(project=PROJECT)
    expected = np.zeros((112, 110), dtype=np.uint16)
    denominator_path = ROOT / "results/prep/shared_contract_v2/reconciliation_v2/corrected_cell_eligibility.csv"
    with denominator_path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            expected[int(row["cell_row"]), int(row["cell_col"])] = int(row["eligible_pixel_count"])
    qa_id = f"projects/{PROJECT}/assets/final/shared_contract_v2/primary/qa_2020"
    eligible_values, eligible_mask = download(ee.Image(qa_id), "eligible")
    eligible = eligible_mask & (eligible_values == 1)
    actual = eligible.reshape(112, 10, 110, 10).sum(axis=(1, 3))
    support = {"qa_asset": qa_id, "eligible_pixel_centres": int(eligible.sum()),
               "canonical_centres": int(expected.sum()), "cell_count": int(expected.size),
               "eligible_cells": int((expected > 0).sum()),
               "zero_eligible_cells": int((expected == 0).sum()),
               "cell_count_mismatches": int(np.count_nonzero(actual != expected))}
    if support["cell_count_mismatches"] or support["eligible_pixel_centres"] != support["canonical_centres"]:
        raise ValueError(f"Canonical eligibility mismatch: {support}")

    maps = {}
    annual = []
    for key, asset in VARIANTS.items():
        values, mask = download(ee.Image(asset), "class_id")
        valid = eligible & mask & np.isin(values, (1, 2, 3, 4))
        maps[key] = (values.astype(np.uint8), valid)
        annual.append({"year": key[0], "variant": key[1], "asset": asset,
                       "valid_class_pixels": int(valid.sum()),
                       "class_pixels": {str(code): int(np.count_nonzero(valid & (values == code)))
                                        for code in (1, 2, 3, 4)}})

    before, before_valid = maps[2020, "primary"]
    transition_rows = []
    for end_variant in ("primary", "l8_only", "l9_only"):
        after, after_valid = maps[2025, end_variant]
        common = before_valid & after_valid
        matrix = np.zeros((4, 4), dtype=np.int64)
        np.add.at(matrix, (before[common].astype(int)-1, after[common].astype(int)-1), 1)
        transition_rows.append({"start_year": 2020, "end_year": 2025, "end_variant": end_variant,
                                "common_valid_pixels": int(common.sum()),
                                "matrix_rows_start_1_to_4_cols_end_1_to_4": matrix.tolist(),
                                "start_class_totals": matrix.sum(axis=1).tolist(),
                                "end_class_totals": matrix.sum(axis=0).tolist()})
    sensor = {}
    for left, right in (("primary", "l8_only"), ("primary", "l9_only"), ("l8_only", "l9_only")):
        a, av = maps[2025, left]
        b, bv = maps[2025, right]
        common = av & bv
        sensor[f"{left}_vs_{right}"] = {"common_valid_pixels": int(common.sum()),
            "disagreeing_pixels": int(np.count_nonzero(common & (a != b))),
            "disagreement_fraction": float(np.mean(a[common] != b[common])) if common.any() else None}

    result = {"release_id": "parth_matched_map_support_v1", "grid_id": "DAYAL_32643_30M_BBOX_V1",
        "grid": {"crs": "EPSG:32643", "transform": GRID["crs_transform"], "width": 1100, "height": 1120},
        "source_commits": {"shared_contract_v2": "af31de4c27a9d521ec47ca04b4d5f7f16469209e",
                           "lulc_v8": "4c0674800e4419725ca8f819c0e81505954f8ff3"},
        "support_reconciliation": support, "annual_maps": annual,
        "matched_2020_2025_transitions": transition_rows,
        "2025_sensor_sensitivity": sensor,
        "interpretation": {"independent_accuracy": "blocked_not_evaluated",
            "map_anomalies": "remain_unresolved; matched support quantifies mapped classes but does not establish real-world change",
            "method_limit": "Exact class-mask and QA support only; this release does not rerun environmental-index or thermal spatial analyses."}}
    args.output.mkdir(parents=True)
    (args.output / "matched_map_support.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (args.output / "annual_class_counts.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["year", "variant", "asset", "valid_class_pixels",
            "class_1_pixels", "class_2_pixels", "class_3_pixels", "class_4_pixels"], lineterminator="\n")
        writer.writeheader()
        for row in annual:
            writer.writerow({"year": row["year"], "variant": row["variant"], "asset": row["asset"],
                "valid_class_pixels": row["valid_class_pixels"], **{f"class_{k}_pixels": v for k,v in row["class_pixels"].items()}})
    print(json.dumps({"support_reconciliation": support, "annual_maps": annual,
                      "matched_2020_2025_transitions": transition_rows, "2025_sensor_sensitivity": sensor}, indent=2))


if __name__ == "__main__":
    main()
