"""Reconcile pinned producer evidence without substituting it for a harmonized release."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess

from .consumer_release import VARIANTS, V7_ROOT
from .grid import ROOT, eligible_pixels, load_contract
from .integration_qa import lattice, reconcile_denominators

PARTH = "1afc26e8fb5d3f25ef3a6c143915694103ce34a5"
DAYAL = "8d13950e6d100b795b5ce6f2e7b4d8b170baef68"
NAVYA = "7bb924879a360ca40c6ddf93f7a3f1a9ef2ba1c4"
V7 = "results/lulc/release/lulc_v7"


def audit(root):
    source_hashes = {}

    def read(ref, path):
        contents = subprocess.check_output(["git", "show", f"{ref}:{path}"], cwd=root)
        source_hashes[f"{ref}:{path}"] = hashlib.sha256(contents).hexdigest()
        return contents.decode("utf-8")

    def table(ref, path):
        return list(csv.DictReader(io.StringIO(read(ref, path))))

    grid, aoi, _ = load_contract(root)
    centres = eligible_pixels(grid, aoi)
    denominator = int(centres.sum())
    retained = [row for row in lattice(grid, centres) if row["retained"]]
    published = table(DAYAL, "results/prep/shared_contract_v2/cell_eligibility.csv")
    reconcile_denominators(retained, published, count_field="eligible_pixel_count", require_match=True)
    v7 = table(PARTH, f"{V7}/manifest.csv")
    index = [r for r in table(PARTH, "manifests/parth.csv") if r["version"] == "lulc_v7"]
    reopened = json.loads(read(PARTH, f"{V7}/verification.json"))
    reopen = {row["asset_uri"]: row for row in reopened["assets"]}
    dayal_rows = table(DAYAL, "manifests/dayal_shared_contract_v2.csv")
    legacy_env = {int(r["year"]): r["asset_uri"] for r in table(NAVYA, "manifests/navya.csv")}
    if (len(v7) != len(VARIANTS) or len(index) != len(VARIANTS) or len(reopen) != len(VARIANTS)
            or len(dayal_rows) != 2 * len(VARIANTS) or {r["asset_uri"] for r in index} != set(reopen)
            or reopened["asset_validation"] != "passed" or not reopened["all_tasks_completed"]):
        raise ValueError("Producer rows do not match the reopened release inventory")
    result = []
    for year, variant in VARIANTS:
        matches = [row for row in v7 if int(row["year"]) == year and row["variant"] == variant]
        row, = matches
        asset = row["asset_uri"]
        name = f"lulc_{year}" + (f"_{variant}" if year == 2025 else "")
        metadata = reopen[asset]
        if (asset != f"{V7_ROOT}/{name}" or row["release_id"] != "lulc_v7"
                or int(row["eligible_aoi_pixel_centers"]) != denominator
                or metadata["dimensions"] != [grid.width, grid.height] or metadata["crs"] != grid.crs
                or metadata["transform"] != list(grid.affine)[:6] or metadata["nodata"] != 0):
            raise ValueError(f"{year}/{variant}: unexpected v7 geometry or identity")
        valid = int(row["valid_pixel_count"])
        counts = {key: int(value) for key, value in json.loads(row["class_pixel_counts"]).items()}
        fractions = json.loads(row["class_fractions_valid_support"])
        if (not 0 < valid <= denominator or valid != metadata["valid_pixel_count"] or sum(counts.values()) != valid
                or abs(float(row["valid_fraction"]) - valid/denominator) > 1e-10
                or any(abs(fractions[key] - count/valid) > 1e-9 for key,count in counts.items())):
            raise ValueError(f"{year}/{variant}: v7 annual denominators do not reconcile")
        dayal = {r["product"]: r for r in dayal_rows if int(r["year"]) == year and r["variant"] == variant}
        if set(dayal) != {"stack", "qa"} or dayal["qa"]["band_order"] != "n_opt,n_temp,eligible":
            raise ValueError(f"{year}/{variant}: missing Dayal source products or eligibility band")
        scenes = json.loads(read(DAYAL, f"results/prep/shared_contract_v2/{variant}/{year}/scenes.json"))
        dayal_scenes = {(s["LANDSAT_PRODUCT_ID"], s["acquisition_utc"][:10]) for s in scenes}
        parth_scenes = {(s["id"], s["date"]) for s in json.loads(row["scene_inventory"])}
        result.append({"year": year, "variant": variant, "lulc_v7_asset": asset,
                       "annual_valid_class_pixels": valid, "annual_valid_fraction": valid/denominator,
                       "producer_reported_2025_common_sensor_support_pixels": int(row["common_valid_pixel_count"])
                       if row["common_valid_pixel_count"] else None,
                       "dayal_stack": dayal["stack"]["asset_uri"], "dayal_qa": dayal["qa"]["asset_uri"],
                       "parth_referenced_stack": json.loads(row["shared_grid_release_id"])["asset_uri"],
                       "scene_ids_and_dates_match": dayal_scenes == parth_scenes,
                       "legacy_env_unaccepted": legacy_env.get(year) if variant == "primary" else None,
                       "harmonized_env": None})
    return {"status": "blocked_not_a_consumer_manifest", "is_fixture": False,
            "canonical_lulc_release_id": "lulc_v7", "eligible_aoi_pixel_centres": denominator,
            "producer_cell_counts_reconciled": len(published), "producer_export_reopened": reopened["asset_validation"],
            "independent_accuracy": reopened["independent_accuracy"], "slots": result, "source_sha256": source_hashes,
            "blockers": [
                "Seven environmental products derived from the corresponding Dayal v2 stacks are unconfirmed or absent.",
                "Parth v7 names earlier v1 stack references. Confirm equivalent inputs with producer evidence before binding v7 to v2.",
                "This reviewer did not access the raster assets or independently validate transitions.",
            ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(audit(ROOT), target, indent=2)
        target.write("\n")


if __name__ == "__main__":
    main()
