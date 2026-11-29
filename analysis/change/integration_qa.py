"""Pulkit's portable, versioned consumer QA and corrected downstream runner."""
import argparse
from contextlib import contextmanager
import csv
import json
from pathlib import Path
import tempfile

import numpy as np

from .consumer_release import SCHEMA, VARIANTS, check_pixel_lineage, inspect_manifest, read_product
from .grid import BLOCK, ROOT, cell_id, cells, eligible_pixels, fingerprint, load_contract
from .hotspots import aggregate_array, infer_year, persistence
from .scale_grid import scale_cells
from .transitions import CLASSES, PAIRS, builtup_summary, reconcile, transition_counts
from .validity import YEARS

RATIOS = {"ndvi": ("nir", "red"), "ndbi": ("swir1", "nir"), "ndwi": ("green", "nir")}
RULES = {"joint_coverage": [50, 80, 90], "large_built_loss_fraction": .30,
         "reversal_high_fraction": .60, "reversal_low_fraction": .30,
         "class_disagreement_fraction": .20, "near_zero_reflectance_sum": .01,
         "ratio_stack_disagreement_abs": .001, "lst_sensor_disagreement_c": 2,
         "hotspot_coverage_percent": 50, "permutations": [999, 4999], "seed": 42}


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows, fields=None):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields or list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


@contextmanager
def new_release(path):
    if path.exists():
        raise FileExistsError(f"Preserve existing output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staging = Path(temp) / "release"
        staging.mkdir()
        yield staging
        staging.rename(path)


def lattice(grid, eligible):
    """Preserve all lattice IDs, including zero-count cells excluded from statistics."""
    if eligible.shape != grid.shape or eligible.dtype != bool:
        raise ValueError("Boolean eligibility must match the canonical grid")
    if grid.height % BLOCK or grid.width % BLOCK:
        raise ValueError("Canonical lattice must contain complete 10×10 pixel windows")
    totals = eligible.reshape(grid.height//BLOCK, BLOCK, grid.width//BLOCK, BLOCK).sum(axis=(1, 3))
    return [dict(cell_id=cell_id(r,c), row=r, col=c, eligible_pixels=int(count), retained=bool(count))
            for (r,c), count in np.ndenumerate(totals)]


def reconcile_denominators(lattice_rows, rows, *, count_field="eligible_pixels", require_match=False):
    expected = {r["cell_id"]: r["eligible_pixels"] for r in lattice_rows}
    intake = {}
    for row in rows:
        cid = row["cell_id"]
        if cid in intake or cid not in expected:
            raise ValueError(f"Duplicate or unexpected cell key: {cid}")
        n = int(row[count_field])
        if not 0 <= n <= BLOCK**2:
            raise ValueError(f"{cid}: denominator outside 0..100")
        intake[cid] = n
    if set(intake) != set(expected):
        raise ValueError(f"Missing cell keys: {sorted(set(expected) - set(intake))[:8]}")
    mismatches = [dict(cell_id=cid, canonical_eligible=expected[cid], reported_eligible=intake[cid])
                  for cid in sorted(expected) if expected[cid] != intake[cid]]
    if require_match and mismatches:
        raise ValueError(f"Canonical denominators differ for {len(mismatches)} cells")
    return mismatches


def flags_row(identity, scope, years, cell, flag, observed, threshold, rule):
    return dict(**identity, variant=scope, start_year=years[0], end_year=years[-1],
                cell_id=cell, flag=flag, observed=observed, threshold=threshold,
                rule=rule, review_status="unreviewed")


def ratio_qa(identity, year, variant, eligible, products):
    stack, masks = products["stack"]
    env, valid_env = products["env"]
    qa, _ = products["qa"]
    for band, (a, b) in RATIOS.items():
        left, right = stack[a], stack[b]
        den = left.astype(float) + right
        mask = eligible & masks[a] & masks[b]
        exposed = eligible & valid_env[band]
        ratio = np.divide(left.astype(float)-right, den, out=np.full(den.shape, np.nan), where=mask & (den != 0))
        unusual = exposed & ((env[band] < -1) | (env[band] > 1))
        small = mask & (np.abs(den) <= RULES["near_zero_reflectance_sum"])
        disagreement = exposed & np.isfinite(ratio) & (np.abs(env[band] - ratio) >= RULES["ratio_stack_disagreement_abs"])
        mask_difference = exposed != (mask & (den != 0))
        for r, c in zip(*np.nonzero(unusual | small | disagreement | mask_difference)):
            yield dict(**identity, year=year, variant=variant, row=int(r), col=int(c), band=band,
                       cell_id=cell_id(r//10,c//10), raw=float(env[band][r,c]), index_valid=bool(exposed[r,c]),
                       numerator_band=a, denominator_other_band=b, operand_a=float(left[r,c]), operand_b=float(right[r,c]),
                       operand_a_valid=bool(masks[a][r,c]), operand_b_valid=bool(masks[b][r,c]),
                       denominator=float(den[r,c]) if mask[r,c] else None, optical_observations=int(qa["n_opt"][r,c]),
                       recalculated=float(ratio[r,c]) if np.isfinite(ratio[r,c]) else None,
                       outside_unit_range=bool(unusual[r,c]), near_zero_denominator=bool(small[r,c]),
                       negative_reflectance=bool(mask[r,c] and (left[r,c]<0 or right[r,c]<0)),
                       ratio_disagreement=bool(disagreement[r,c]), validity_disagreement=bool(mask_difference[r,c]),
                       review_status="unreviewed")


def summarize_cells(variants, features, eligible, identity):
    annual, matched, transitions, flags = [], [], [], []
    primaries = {year: variants[year, "primary"] for year in YEARS}
    for (year, variant), (classes, cv, env, ev) in variants.items():
        for feature in features:
            p = feature["properties"]
            sl = np.s_[p["source_row_start"]:p["source_row_stop"], p["source_col_start"]:p["source_col_stop"]]
            domain = eligible[sl]
            cid, denominator = p["cell_id"], p["eligible_pixel_count"]
            support = domain & cv[sl]
            n = int(support.sum())
            counts = [int(np.count_nonzero(support & (classes[sl] == code))) for code in CLASSES]
            row = dict(**identity, year=year, variant=variant, cell_id=cid, eligible_pixels=denominator,
                       class_valid_pixels=n, **{f"class_{code}_fraction": count/n if n else None
                                                for code, count in zip(CLASSES, counts)})
            for band, values in env.items():
                valid = domain & ev[band][sl]
                row[f"{band}_valid_pixels"] = int(valid.sum())
                row[f"{band}_mean"] = float(values[sl][valid].mean(dtype="float64")) if valid.any() else None
            joint = domain & np.logical_and.reduce([mask[sl] for mask in ev.values()])
            row["joint_env_valid_pixels"] = int(joint.sum())
            row["joint_env_valid_fraction"] = int(joint.sum())/denominator
            row.update({f"joint_env_{band}_mean": float(values[sl][joint].mean(dtype="float64"))
                        if joint.any() else None for band, values in env.items()})
            annual.append(row)
            if variant == "primary" and (n < .8*denominator or row["lst_c_valid_pixels"] < .8*denominator):
                flags.append(flags_row(identity, variant, (year,), cid, "missing_annual_support",
                                      min(n, row["lst_c_valid_pixels"])/denominator, .8, "min(class,LST) coverage < limit"))
    comparisons = [(start,end,"primary") for start,end in PAIRS] + [
        (start,end,variant) for start,end in PAIRS if end == 2025 for variant in ("l8_only","l9_only")]
    for start, end, variant in comparisons:
        before, bv, benv, bem = primaries[start]
        after, av, aenv, aem = variants[end,variant]
        matrix, a, b, count = transition_counts(before, after, eligible, old_mask=bv, new_mask=av)
        reconcile(matrix, a, b, count, .0009)
        transitions.extend(dict(**identity, variant=variant, start_year=start, end_year=end, start_class=x, end_class=y,
                                pixels=int(matrix[i,j]), area_km2=float(matrix[i,j]*.0009))
                           for i,x in enumerate(CLASSES) for j,y in enumerate(CLASSES))
        for code, i in zip(CLASSES, range(4)):
            if a[i] and not b[i]:
                flags.append(flags_row(identity, variant, (start,end), "AOI", "class_disappearance",
                                      f"{a[i]}->{b[i]}", 0, f"class {code} positive at start and zero at end on common pixels"))
        change = builtup_summary(matrix, start, end, .0009)
        if count and (a[0]-b[0])/count >= RULES["large_built_loss_fraction"]:
            flags.append(flags_row(identity, variant, (start,end), "AOI", "large_built_up_loss",
                                  (a[0]-b[0])/count, RULES["large_built_loss_fraction"],
                                  f"common-footprint loss in fraction; net km2={change['net_change_km2']}"))
        for feature in features:
            p = feature["properties"]
            sl = np.s_[p["source_row_start"]:p["source_row_stop"], p["source_col_start"]:p["source_col_stop"]]
            domain = eligible[sl]
            cid, denominator = p["cell_id"], p["eligible_pixel_count"]
            class_support = domain & bv[sl] & av[sl]
            class_n = int(class_support.sum())
            joint = class_support & bem["lst_c"][sl] & aem["lst_c"][sl]
            n = int(joint.sum())
            loss = ((np.count_nonzero(class_support & (before[sl]==1))-np.count_nonzero(class_support & (after[sl]==1)))
                    /class_n if class_n else None)
            if loss is not None and class_n >= .8*denominator and loss >= RULES["large_built_loss_fraction"]:
                flags.append(flags_row(identity,variant,(start,end),cid,"large_built_up_loss",
                                       loss,RULES["large_built_loss_fraction"],"built fraction loss on common class pixels"))
            if n*100 < 80*denominator:
                flags.append(flags_row(identity,variant,(start,end),cid,"missing_period_support",
                                      n/denominator,.8,"joint class and thermal coverage < limit"))
            row = dict(**identity, variant=variant, start_year=start,end_year=end,cell_id=cid,eligible_pixels=denominator,
                       joint_class_pixels=class_n, joint_class_thermal_pixels=n,
                       joint_class_thermal_fraction=n/denominator, built_fraction_loss_class_only=loss)
            row.update({f"eligible_{threshold}pct": n*100 >= threshold*denominator for threshold in RULES["joint_coverage"]})
            for basis, valid, total in (("class", class_support, class_n), ("joint", joint, n)):
                for label, raster in (("start", before), ("end", after)):
                    row.update({f"{basis}_{label}_class_{code}_fraction": int(np.count_nonzero(valid & (raster[sl]==code)))/total
                                if total else None for code in CLASSES})
            row["lst_change_c"] = float(aenv["lst_c"][sl][joint].mean(dtype="float64")-benv["lst_c"][sl][joint].mean(dtype="float64")) if n else None
            matched.append(row)
    for y0, y1, y2 in zip(YEARS, YEARS[1:], YEARS[2:]):
        maps = [primaries[y][0] for y in (y0,y1,y2)]
        common = eligible & np.logical_and.reduce([primaries[y][1] for y in (y0,y1,y2)])
        for f in features:
            p = f["properties"]
            sl = np.s_[p["source_row_start"]:p["source_row_stop"], p["source_col_start"]:p["source_col_stop"]]
            valid = common[sl]
            n = int(valid.sum())
            if n*100 < 80*p["eligible_pixel_count"]:
                continue
            hi, lo = RULES["reversal_high_fraction"], RULES["reversal_low_fraction"]
            for code in CLASSES:
                first, middle, last = fractions = [np.count_nonzero(valid & (values[sl] == code))/n for values in maps]
                if (first >= hi and middle <= lo and last >= hi) or (first <= lo and middle >= hi and last <= lo):
                    flag = "abrupt_built_fraction_reversal" if code == 1 else "abrupt_class_fraction_reversal"
                    flags.append(flags_row(identity,"primary",(y0,y1,y2),p["cell_id"],flag,
                                          "|".join(f"{value:.8f}" for value in fractions),f"{lo}/{hi}",
                                          f"class {code} low/high reversal with middle {y1}; three-epoch common support"))
    for left, right in (("primary","l8_only"),("primary","l9_only"),("l8_only","l9_only")):
        a, av, ae, aem = variants[2025,left]
        b, bv, be, bem = variants[2025,right]
        for f in features:
            p = f["properties"]
            sl = np.s_[p["source_row_start"]:p["source_row_stop"], p["source_col_start"]:p["source_col_stop"]]
            support = eligible[sl] & av[sl] & bv[sl]
            case = (2025,)
            if support.sum()*100 >= 80*p["eligible_pixel_count"]:
                different = float(np.mean((a[sl]!=b[sl])[support]))
                if different >= RULES["class_disagreement_fraction"]:
                    flags.append(flags_row(identity,f"{left}/{right}",case,p["cell_id"],"class_source_disagreement",
                                          different,RULES["class_disagreement_fraction"],"share of unequal class codes on common valid pixels"))
            thermal = eligible[sl] & aem["lst_c"][sl] & bem["lst_c"][sl]
            if thermal.sum()*100 >= 80*p["eligible_pixel_count"]:
                difference = float(np.mean((ae["lst_c"][sl]-be["lst_c"][sl])[thermal],dtype="float64"))
                if abs(difference) >= RULES["lst_sensor_disagreement_c"]:
                    flags.append(flags_row(identity,f"{left}/{right}",case,p["cell_id"],"thermal_sensor_disagreement",
                                           difference,RULES["lst_sensor_disagreement_c"],"absolute mean LST difference on common valid pixels"))
    return annual, matched, transitions, flags


def archived_evidence(root, output, grid, eligible):
    """Reconcile tracked denominators and summarize frozen evidence without mixing releases."""
    thermal = root/"results/thermal"
    change = root/"results/change"
    lattice_rows = lattice(grid, eligible)
    identity = {"grid_id":grid.grid_id, "release_id":"archived-consumer-qa-v1", "is_fixture":False}
    denominators, summary, diagnostics, flags = [], [], [], []
    paths = []
    for year in YEARS:
        source = thermal/f"cell_stats_{year}.csv"
        paths.append(source)
        rows = read_csv(source)
        diffs = reconcile_denominators(lattice_rows, rows)
        denominators.extend(dict(**identity,year=year,**r) for r in diffs)
        summary.append(dict(year=year,canonical_pixels=int(eligible.sum()),
                            archived_pixels=sum(int(r["eligible_pixels"]) for r in rows),
                            differing_cell_counts=len(diffs)))
    regression = thermal/"regression.csv"
    paths.append(regression)
    for row in read_csv(regression):
        selected = {k:float(row[k]) for k in ("r2","condition_number","max_abs_predictor_correlation",
                                              "moran_i_residuals","ndvi_coefficient","ndbi_coefficient","ndwi_coefficient")}
        diagnostics.append(dict(**identity,year=int(row["year"]),n_cells=int(row["n_cells"]),**selected,
                                source_path=regression.relative_to(root).as_posix(),scientific_status="experimental"))
    validation = thermal/"validation_final.json"
    paths.append(validation)
    ratios = []
    for row in json.loads(validation.read_text(encoding="utf-8")):
        for band in RATIOS:
            low, high = (row["quantiles"][f"{band}_{p}"] for p in ("p0","p100"))
            ratios.append(dict(**identity,year=row["year"],band=band,minimum=low,maximum=high,
                               outside_unit_range=low < -1 or high > 1,operand_diagnosis="not_evaluated",
                               asset_id=row["asset_uri"],review_status="unreviewed"))
    transitions = change/"phase2/final/v1/builtup_change.csv"
    class_area = change/"phase2/final/v1/class_area.csv"
    paths.extend((transitions,class_area))
    land = {}
    for row in read_csv(class_area):
        if row["mask_basis"] == "pairwise":
            land.setdefault((int(row["y0"]),int(row["y1"]),row["class_id"]),{})[row["position"]] = int(row["n_pixels"])
    for pair, values in sorted(land.items()):
        start, end, code = pair
        if values["start"] and not values["end"]:
            flags.append(flags_row(identity,"archived_aligned_v4",(start,end),"AOI","class_disappearance",
                                  f'{values["start"]}->0',0,f"class {code} disappeared on archived pairwise support"))
    for row in read_csv(transitions):
        n = int(row["comparison_n_pixels"])
        if n:
            loss = -int(row["net_change_n_pixels"])/n
            if loss >= RULES["large_built_loss_fraction"]:
                flags.append(flags_row(identity,"archived_aligned_v4",(int(row["y0"]),int(row["y1"])),"AOI",
                                      "large_built_up_loss",loss,RULES["large_built_loss_fraction"],
                                      "net mapped built-up loss divided by common valid count"))
    with new_release(output) as stage:
        write_csv(stage/"canonical_lattice.csv",[dict(**identity,**r) for r in lattice_rows])
        write_csv(stage/"denominator_differences.csv",denominators)
        write_csv(stage/"thermal_regression_diagnostics.csv",diagnostics)
        write_csv(stage/"archived_index_extrema.csv",ratios)
        write_csv(stage/"archived_temporal_flags.csv",flags)
        save(stage/"status.json",{**identity,"denominator_reconciliation":summary,"rules":RULES,
             "source_sha256":{p.relative_to(root).as_posix():fingerprint(p) for p in paths},
             "statuses":{"canonical_lattice":"validated","legacy_denominator_difference":"validated",
                         "archived_regression_associations":"experimental","definitive_lulc_transitions":"blocked",
                         "corrected_annual_and_matched_cell_statistics":"blocked",
                         "corrected_hotspot_persistence_scale_sensitivity":"blocked",
                         "pixel_level_ratio_root_cause":"not_evaluated",
                         "new_uncertainty_estimates":"not_evaluated"},
             "blocker":"Await harmonized producer manifests, exact-grid arrays/assets and dated independent classification evidence.",
             "legacy_policy":"Archived means and numerators stay unchanged because the pixel support cannot be recovered from aggregate CSVs."})


def independent_gate(path, release_id, manifest_sha):
    if path is None:
        return False
    approval = json.loads(path.read_text(encoding="utf-8"))
    if approval.get("release_id") != release_id or approval.get("manifest_sha256") != manifest_sha:
        raise ValueError("Independent reference gate identifies different release contents")
    rows = approval.get("periods", [])
    decisions = {(r["start_year"],r["end_year"]):r for r in rows}
    if len(decisions) != len(rows):
        raise ValueError("Duplicate independent-reference period decisions")
    return all(decisions.get(pair, {}).get("status") == "validated"
               and decisions[pair].get("dated_reference_evidence")
               and decisions[pair].get("approval_record") for pair in PAIRS)


def run_release(path, output, grid, eligible, *, ee=None, approval=None, allow_fixture=False):
    release, rows = inspect_manifest(path, grid, allow_fixture=allow_fixture)
    digest = fingerprint(path)
    gate = independent_gate(approval, release["release_id"], digest)
    identity = {"release_id":release["release_id"], "grid_id":grid.grid_id, "is_fixture":release["is_fixture"]}
    variants, metadata = {}, []
    features = cells(grid, eligible)
    canonical = lattice(grid,eligible)
    delivered = release.get("canonical_lattice")
    count_evidence = "recomputed_from_documented_pixel_centre_rule"
    if delivered:
        counts = path.parent/delivered["path"]
        if fingerprint(counts) != delivered["sha256"]:
            raise ValueError("Producer eligibility table checksum mismatch")
        domain = delivered.get("domain", "full_lattice")
        if domain not in ("full_lattice", "eligible_only"):
            raise ValueError("Unknown producer eligibility table domain")
        comparison = canonical if domain == "full_lattice" else [row for row in canonical if row["retained"]]
        reconcile_denominators(comparison,read_csv(counts),count_field=delivered.get("count_field","eligible_pixels"),
                               require_match=True)
        count_evidence = delivered["sha256"]
    with new_release(output) as stage:
        with (stage/"thermal_pixel_flags.csv").open("w",newline="",encoding="utf-8") as stream:
            writer = None
            for year, variant in VARIANTS:
                products = {product:read_product(rows[year,variant,product],path,grid,ee) for product in SCHEMA}
                check_pixel_lineage(products,eligible,len(rows[year,variant,"stack"]["scenes"]))
                for product,(values,masks) in products.items():
                    metadata.append(dict(year=year,variant=variant,product=product,
                                         asset=rows[year,variant,product]["asset_id"],version=rows[year,variant,product]["version"],
                                         scene_counts=rows[year,variant,product]["scene_count_by_sensor"],
                                         scenes=rows[year,variant,product]["scenes"],
                                         valid_aoi_pixels={b:int((eligible & masks[b]).sum()) for b in values}))
                for flag in ratio_qa(identity,year,variant,eligible,products):
                    if writer is None:
                        writer = csv.DictWriter(stream,fieldnames=list(flag),lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(flag)
                classes, cv = products["lulc"]
                env, ev = products["env"]
                variants[year,variant] = classes["class_id"], cv["class_id"], env, ev
            if writer is None:
                stream.write("release_id,grid_id,is_fixture,year,variant,row,col,band,cell_id,review_status\n")
        annual, matched, transitions, flags = summarize_cells(variants,features,eligible,identity)
        write_csv(stage/"canonical_lattice.csv",[dict(**identity,**r) for r in canonical])
        write_csv(stage/"annual_cells.csv",annual)
        write_csv(stage/"matched_period_cells.csv",matched)
        write_csv(stage/"transitions.csv",transitions)
        write_csv(stage/"temporal_flags.csv",flags,fields=list(flags_row(identity,"primary",(2005,),"","",None,None,"")))
        scale_features = {300:features,600:scale_cells(grid,eligible,20)}
        sensitivity, inference = [], []
        for size, spatial in scale_features.items():
            ids = [f["properties"]["cell_id"] for f in spatial]
            for permutations in RULES["permutations"]:
                for scenario in ("primary","l8_only","l9_only"):
                    if scenario != "primary" and permutations != 999:
                        continue
                    observations = []
                    for year in YEARS:
                        variant = scenario if year == 2025 else "primary"
                        _, _, values, masks = variants[year,variant]
                        records = aggregate_array(year,values["lst_c"],masks["lst_c"],spatial,eligible)
                        inferred, audit, _ = infer_year(records,spatial,permutations=permutations,seed=RULES["seed"])
                        observations.extend(inferred)
                        inference.append(dict(scale_m=size, B=permutations, scenario=scenario, year=year,
                                              tested=sum(r["test_valid"] for r in inferred),
                                              excluded=sum(not r["coverage_eligible"] for r in inferred),
                                              components=audit.get("components")))
                    persisted = persistence(observations,ids)
                    stem = f"{size}m_b{permutations}_{scenario}"
                    run_identity = {**identity,"grid_id":spatial[0]["properties"]["grid_id"]}
                    write_csv(stage/f"hotspot_{stem}.csv",[dict(**run_identity,**r) for r in observations])
                    write_csv(stage/f"persistence_{stem}.csv",[dict(**run_identity,**r) for r in persisted])
                    denominators = {f["properties"]["cell_id"]:f["properties"]["eligible_pixel_count"] for f in spatial}
                    sensitivity.append(dict(**identity,scale_m=size,B=permutations,scenario=scenario,
                                            persistent_cells=sum(r["persistent"] is True for r in persisted),
                                            undefined_cells=sum(r["persistent"] is None for r in persisted),
                                            persistent_area_km2=.0009*sum(denominators[r["cell_id"]] for r in persisted if r["persistent"] is True)))
        write_csv(stage/"scale_sensitivity.csv",sensitivity)
        support = [{"start_year":a,"end_year":b,"variant":variant,**{f"eligible_{cut}pct_cells":sum(
                    r[f"eligible_{cut}pct"] for r in matched if (r["start_year"],r["end_year"],r["variant"])==(a,b,variant))
                    for cut in RULES["joint_coverage"]}} for a,b,variant in sorted({
                        (r["start_year"],r["end_year"],r["variant"]) for r in matched})]
        save(stage/"status.json",{**identity,"manifest_sha256":digest,"approval_sha256":fingerprint(approval) if approval else None,
             "rules":RULES,"products":metadata,"hotspot_runs":inference,"matched_coverage_sensitivity":support,
             "producer_denominator_crosscheck":count_evidence,
             "statuses":{"consumer_contract":"experimental" if release["is_fixture"] else "validated",
                         "definitive_lulc_transitions":"validated" if gate and not release["is_fixture"] else "blocked",
                         "mapped_transition_counts":"experimental","thermal_spatial_associations":"experimental"},
             "files":{p.name:fingerprint(p) for p in sorted(stage.iterdir())}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    commands = parser.add_subparsers(dest="command",required=True)
    audit = commands.add_parser("archived")
    audit.add_argument("--output",type=Path,required=True)
    run = commands.add_parser("run")
    run.add_argument("--manifest",type=Path,required=True)
    run.add_argument("--approval",type=Path)
    run.add_argument("--ee-project")
    run.add_argument("--allow-fixture",action="store_true")
    run.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    grid,aoi,_ = load_contract(args.root)
    eligible = eligible_pixels(grid,aoi)
    try:
        if args.command == "archived":
            archived_evidence(args.root,args.output,grid,eligible)
        else:
            ee = None
            if args.ee_project:
                import ee
                ee.Initialize(project=args.ee_project)
            run_release(args.manifest,args.output,grid,eligible,ee=ee,approval=args.approval,
                        allow_fixture=args.allow_fixture)
    except (ValueError,KeyError,OSError) as exc:
        parser.exit(1,f"Consumer QA rejected input: {exc}\n")


if __name__ == "__main__":
    main()
