"""Windows-portable consumer checks with explicitly synthetic source arrays."""
import json
from pathlib import Path

from affine import Affine
import numpy as np
import pytest

from analysis.change.consumer_release import (QA, SCHEMA, VARIANTS, check_pixel_lineage,
                                               inspect_manifest, product_schema, validate_arrays)
from analysis.change.grid import Grid, eligible_pixels, fingerprint, load_contract
from analysis.change.integration_qa import (archived_evidence, lattice, ratio_qa,
                                            reconcile_denominators, run_release)

ROOT = Path(__file__).resolve().parents[2]


def test_real_lattice_and_legacy_reconciliation(tmp_path):
    grid, aoi, _ = load_contract(ROOT)
    mask = eligible_pixels(grid,aoi)
    rows = lattice(grid,mask)
    assert len(rows) == 112*110
    assert sum(r["eligible_pixels"] for r in rows) == 1202707
    assert sum(r["retained"] for r in rows) == 12211
    assert next(r for r in rows if r["cell_id"] == "r000_c022")["eligible_pixels"] == 4
    with pytest.raises(ValueError,match="Duplicate"):
        reconcile_denominators(rows,[*rows,rows[0]])
    with pytest.raises(ValueError,match="Missing"):
        reconcile_denominators(rows,rows[1:])
    archived_evidence(ROOT,tmp_path/"archived",grid,mask)
    check = json.loads((tmp_path/"archived/status.json").read_text())
    assert all(r["differing_cell_counts"] == 46 and r["archived_pixels"] == 1202711
               for r in check["denominator_reconciliation"])


@pytest.fixture
def delivery(tmp_path):
    grid = Grid("fixture-source","fixture-aoi","EPSG:32643",Affine(30,0,100,0,-30,1200),40,40)
    eligible = np.ones(grid.shape,dtype=bool)
    eligible[:10,:10] = False
    eligible[10,:5] = False
    yoy = np.arange(grid.height*grid.width).reshape(grid.shape)/1000
    identity = dict(release_id="fixture-integration",grid_id=grid.source_grid_id,aoi_version=grid.aoi_version,
                    crs=grid.crs,dimensions=[40,40],affine=list(grid.affine)[:6])
    records = []
    for (year,variant),sensors in VARIANTS.items():
        scenes = [dict(id=f"{sensor}-{year}",sensor=sensor,date=f"{year}-04-30") for sensor in sensors]
        processing = {sensor:dict(qa_excluded=sorted(QA|({"cirrus"} if sensor != "LT05" else set())),
                         preserve_water=True, optical_bands=[f"SR_B{i}" for i in (
                             (1,2,3,4,5,7) if sensor == "LT05" else (2,3,4,5,6,7))],
                         thermal_band="ST_B6" if sensor == "LT05" else "ST_B10",
                         reflectance_scale_offset=[.0000275,-.2],kelvin_scale_offset=[.00341802,149.0])
                      for sensor in sensors}
        for product,(names,units,dtype,nodata) in SCHEMA.items():
            if product == "qa":
                names,units,dtype,nodata = product_schema(product, ["n_opt","n_temp","eligible"])
            values = {}
            for band in names:
                default = 1 if product == "qa" else {"red":.1,"nir":.2,"green":.1,"swir1":.2,"lst_k":300}.get(band,.15)
                if band == "class_id":
                    default = 2 if year == 2010 or variant == "l9_only" else 1
                if band == "lst_c":
                    default = 300-273.15
                if band in ("ndvi","ndwi"):
                    default = 1/3 if band == "ndvi" else -1/3
                if band == "ndbi":
                    default = 0
                payload = (default+yoy).astype(dtype) if band in ("lst_c","lst_k") else np.full(grid.shape,default,dtype=dtype)
                values[band] = payload
                values[f"mask_{band}"] = np.ones(grid.shape,dtype=bool)
            if year == 2025 and product == "env":
                values["ndvi"][15,15] = 1.25
            if product == "qa":
                values["eligible"] = eligible.astype(dtype)
            if year == 2020 and product == "lulc":
                values["class_id"][15,15] = 0
                values["mask_class_id"][15,15] = False
            path = tmp_path/f"{year}-{variant}-{product}.npz"
            np.savez(path,**values)
            records.append(dict(**identity,year=year,variant=variant,product=product,version="synthetic-v1",
                                asset_id=f"fixture/{year}/{variant}/{product}",
                                source_stack_asset=f"fixture/{year}/{variant}/stack",validity="per_band_binary_mask",
                                window=[f"{year}-01-01",f"{year}-05-01"],collection="Collection 2 Level 2",
                                scenes=scenes,scene_count_by_sensor={s:1 for s in sensors},sensor_processing=processing,
                                bands=list(names),units=list(units),dtype=dtype.name,nodata=nodata,
                                class_codes={"1":"built-up","2":"vegetation","3":"agriculture/barren","4":"water"},
                                npz=path.name,sha256=fingerprint(path)))
    original = tmp_path/"synthetic-producer.json"
    original.write_text(json.dumps(records),encoding="utf-8")
    for row in records:
        row.update(producer_manifest=original.name,producer_manifest_sha256=fingerprint(original))
    manifest = tmp_path/"manifest.json"
    manifest.write_text(json.dumps(dict(**identity,schema_version=1,is_fixture=True,products=records)),encoding="utf-8")
    return manifest,grid,eligible


@pytest.mark.parametrize(("change","message"), [
    ({"affine":[30,0,101,0,-30,1200]},"product identity"),
    ({"dimensions":[39,40]},"product identity"),
    ({"units":["bad"]},"bands, units"),
    ({"source_stack_asset":"wrong"},"source stack"),
    ({"nodata":-8},"bands, units"),
    ({"producer_manifest_sha256":"wrong"},"producer manifest checksum"),
    ({"window":["2005-01-01","2005-04-01"]},"acquisition window"),
    ({"scenes":[{"id":"s","sensor":"LC08","date":"2005-04-30"}]},"sensor or date"),
])
def test_reject_manifest_mismatch(delivery,change,message):
    manifest,grid,_ = delivery
    content = json.loads(manifest.read_text())
    content["products"][2].update(change)
    manifest.write_text(json.dumps(content))
    with pytest.raises(ValueError,match=message):
        inspect_manifest(manifest,grid,allow_fixture=True)


def test_raw_arrays_and_mask_diagnosis(delivery):
    manifest,grid,eligible = delivery
    _,rows = inspect_manifest(manifest,grid,allow_fixture=True)
    arrays = {}
    for product in SCHEMA:
        with np.load(manifest.parent/rows[2025,"primary",product]["npz"],allow_pickle=False) as bundle:
            arrays[product] = dict(bundle)
    source = arrays["lulc"]
    source["class_id"][10,10] = 5
    with pytest.raises(ValueError,match="Unexpected unmasked class"):
        validate_arrays(source,"lulc",grid)
    source["class_id"][10,10] = 0
    with pytest.raises(ValueError,match="nodata"):
        validate_arrays(source,"lulc",grid)
    source["mask_class_id"][10,10] = False
    arrays["stack"]["nir"][15,15] = .02
    arrays["stack"]["red"][15,15] = -.016
    products = {name:validate_arrays(rasters,name,grid,rows[2025,"primary",name]["bands"])
                for name,rasters in arrays.items()}
    records = list(ratio_qa({},2025,"primary",eligible,products))
    flag = next(r for r in records if r["band"]=="ndvi" and r["outside_unit_range"])
    assert flag["raw"] == 1.25 and flag["near_zero_denominator"] and flag["negative_reflectance"]
    assert flag["denominator"] == pytest.approx(.004)
    arrays["qa"]["n_temp"][15,15] = 0
    with pytest.raises(ValueError,match="count support"):
        check_pixel_lineage(products,eligible,2)


def test_portable_pipeline_preserves_versions_and_outputs(delivery,tmp_path):
    import csv
    manifest,grid,eligible = delivery
    output = tmp_path/"fixture-output"
    run_release(manifest,output,grid,eligible,allow_fixture=True)
    report = json.loads((output/"status.json").read_text())
    assert report["is_fixture"] and report["statuses"]["definitive_lulc_transitions"] == "blocked"
    flags = (output/"temporal_flags.csv").read_text()
    assert all(x in flags for x in ("class_disappearance","abrupt_built_fraction_reversal","class_source_disagreement"))
    assert len(report["matched_coverage_sensitivity"]) == 9
    assert (output/"hotspot_300m_b4999_primary.csv").exists()
    assert (output/"persistence_600m_b999_l9_only.csv").exists()
    with (output/"annual_cells.csv").open(newline="") as source:
        row = next(r for r in csv.DictReader(source) if r["year"] == "2020" and r["cell_id"] == "r001_c001")
        assert row["eligible_pixels"] == "100" and row["class_valid_pixels"] == "99"
        assert row["class_1_fraction"] == "1.0"
    with (output/"matched_period_cells.csv").open(newline="") as source:
        row = next(r for r in csv.DictReader(source) if r["start_year"] == "2015" and r["cell_id"] == "r001_c001")
        assert row["joint_class_thermal_pixels"] == "99" and row["joint_class_thermal_fraction"] == "0.99"
    with pytest.raises(FileExistsError):
        run_release(manifest,output,grid,eligible,allow_fixture=True)
