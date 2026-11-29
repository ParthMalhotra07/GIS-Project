"""F06 descriptive distance profiles and supported adjusted associations."""

from collections import Counter, defaultdict
from datetime import date
import json
import math

import numpy as np
from pyproj import CRS, Transformer
import shapely
from shapely.geometry import mapping, shape

from analysis.change.grid import fingerprint

from .exposure import check_thermal_review, number
from .release import load_release, staged_output, write_csv, write_json

SITE_TYPES = ("lake", "vegetation")
EXCLUSION_TYPE = "permanent_water_mask"
COVARIATES = ("vegetation_frac", "built_frac")


def validate_config(config):
    if ("primary" not in config["scenarios"] or config["heat_year"] != 2020
            or not config["version"] or type(config["seed"]) is not int or config["seed"] < 0
            or config["minimum_independent_groups"] < 3 or config["bootstrap_replicates"] < 0
            or not math.isfinite(config["spatial_block_m"]) or config["spatial_block_m"] <= 0):
        raise ValueError("Invalid F06 observation year, scenarios or inference settings")
    for scenario in config["scenarios"].values():
        edges = scenario["bands_m"]
        if (len(edges) < 3 or edges[0] != 0 or sorted(set(edges)) != edges
                or any(type(edge) is not int for edge in edges)
                or not 0 < scenario["minimum_thermal_coverage"] <= 1
                or not math.isfinite(scenario["minimum_site_area_m2"]) or scenario["minimum_site_area_m2"] <= 0):
            raise ValueError("Distance edges must be increasing from zero, with positive area and coverage thresholds")


def load_sites(path, manifest, year):
    source = json.loads(path.read_text())
    if (source.get("is_fixture") is not manifest["is_fixture"] or not source.get("version")
            or not source.get("source_id") or not source.get("attribution") or not source.get("license")):
        raise ValueError("Site geometry source is missing provenance or differs in fixture identity")
    layer = (path.parent / source["path"]).resolve()
    if fingerprint(layer) != source["sha256"]:
        raise ValueError("Site geometry checksum mismatch")
    if source.get("observation_year") != year:
        raise ValueError("Site boundary observation year differs from the heat year")
    seen, sites = set(), []
    for feature in json.loads(layer.read_text())["features"]:
        properties = feature["properties"]
        sid, subtype = properties["site_id"], properties["site_type"]
        if not sid or sid in seen or subtype not in (*SITE_TYPES, EXCLUSION_TYPE) or not properties.get("source_feature_id"):
            raise ValueError(f"Missing or duplicate site identity: {sid}")
        observed = properties.get("observation_date")
        geom = shape(feature["geometry"])
        if (observed is not None and date.fromisoformat(observed).year != year) or properties["observation_year"] != year:
            raise ValueError(f"Site date differs from the selected observation year: {sid}")
        if not geom.is_valid or geom.is_empty or geom.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError(f"Invalid dated site polygon: {sid}")
        seen.add(sid)
        sites.append({**properties, "geometry": geom})
    return source, sorted(sites, key=lambda site: site["site_id"])


def weighted_stats(values, weights):
    if not len(values):
        return None, None
    values, weights = np.asarray(values), np.asarray(weights)
    order = np.argsort(values, kind="stable")
    midpoint = weights.sum() / 2
    index = np.searchsorted(np.cumsum(weights[order]), midpoint)
    return float(np.average(values, weights=weights)), float(values[order[index]])


def group_sites(sites, envelopes, block_size):
    """Group overlapping neighborhoods or sites in the same projected spatial block."""
    parents = list(range(len(sites)))

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    def connect(a, b):
        a, b = sorted((find(a), find(b)))
        parents[b] = a

    tree = shapely.STRtree(envelopes)
    for i, j in zip(*tree.query(envelopes, predicate="intersects")):
        if i < j:
            connect(i, j)
    blocks = {}
    for i, site in enumerate(sites):
        point = site["geometry"].representative_point()
        block = (math.floor(point.x / block_size), math.floor(point.y / block_size))
        connect(i, blocks.setdefault(block, i))
    return [sites[find(i)]["site_id"] for i in range(len(sites))]


def profiles(sites, cells, observations, footprint, scenario, identity, config):
    """Split exact overlap areas by nearest site boundary to the clipped cell's anchor."""
    edges = scenario["bands_m"]
    active = [site for site in sites if site["site_type"] in SITE_TYPES
              and site["geometry"].area >= scenario["minimum_site_area_m2"]
              and footprint.covers(site["geometry"].representative_point())]
    if not active:
        return [], []
    interiors = np.array([site["geometry"] for site in sites], dtype=object)
    interior_index = shapely.STRtree(interiors)

    def local_interiors(geometry):
        return shapely.union_all(interiors[interior_index.query(geometry, predicate="intersects")])

    shapes = [site["geometry"] for site in active]
    boundaries = [geom.boundary for geom in shapes]
    rings = [[geom.buffer(edge, quad_segs=16) if edge else geom for edge in edges] for geom in shapes]
    envelopes = [site_rings[-1] for site_rings in rings]
    groups = group_sites(active, envelopes, config["spatial_block_m"])
    bands = [[near.difference(previous) for previous, near in zip(buffers, buffers[1:])]
             for buffers in rings]
    cell_i, site_i = shapely.STRtree(envelopes).query(cells, predicate="intersects")
    neighbors = defaultdict(list)
    for c, s in zip(cell_i, site_i):
        neighbors[c].append(s)
    support = defaultdict(list)
    thermal = defaultdict(list)
    covariates = defaultdict(list)
    for ci, nearby in neighbors.items():
        cell = cells[ci]
        usable = cell.difference(local_interiors(cell))
        if usable.is_empty:
            continue
        point = cell.representative_point()
        ordered = sorted(nearby, key=lambda i: (point.distance(boundaries[i]), active[i]["site_id"]))
        already_claimed = 0.0
        for i in ordered:
            claimed = usable.intersection(envelopes[i])
            if claimed.area <= 0:
                continue
            usable = usable.difference(claimed)
            already_claimed += claimed.area
            for j, band in enumerate(bands[i]):
                piece = claimed.intersection(band)
                area = piece.area
                if area <= 0:
                    continue
                key = (i, j)
                support[key].append(piece)
                values = observations[ci]
                if values["lst_mean_c"] is not None and values["thermal_valid_frac"]:
                    thermal[key].append((values["lst_mean_c"], area * values["thermal_valid_frac"]))
                    # Complete support in both layers avoids inferring a joint mask
                    # from partially covered annual marginal summaries.
                    if (all(values[name] is not None for name in COVARIATES)
                            and (values["lulc_valid_frac"] or 0) >= 1 - 1e-9
                            and values["thermal_valid_frac"] >= 1 - 1e-9):
                        covariates[key].append((values["lst_mean_c"], *(values[name] for name in COVARIATES), area))
        if already_claimed > cell.area + max(1e-5, cell.area * 1e-9):
            raise ValueError("Cooling bands double-count area inside a cell")

    rows, geometries = [], []
    for i, site in enumerate(active):
        site_rows = []
        exclusions = local_interiors(envelopes[i])
        for j, band in enumerate(bands[i]):
            key = (i, j)
            exterior = band.difference(exclusions)
            before_clipping = exterior.area
            analysis_area = math.fsum(piece.area for piece in support[key])
            values, weights = zip(*thermal[key]) if thermal[key] else ([], [])
            mean, median = weighted_stats(values, weights)
            valid_area = math.fsum(weights)
            coverage = valid_area / analysis_area if analysis_area else None
            paired = covariates[key]
            paired_area = math.fsum(item[-1] for item in paired)
            paired_means = (np.average(np.array(paired)[:, :-1], axis=0, weights=np.array(paired)[:, -1])
                            if paired else [None, None, None])
            minimum = scenario["minimum_thermal_coverage"]
            eligible = mean is not None and coverage >= minimum
            reasons = ("no_exterior_band_in_footprint" if not analysis_area else
                       "no_thermal_support" if mean is None else "low_thermal_coverage" if not eligible else None)
            # Store both the original exterior band area and the effect of clipping.
            aoi_area = exterior.intersection(footprint).area
            site_rows.append({
                **identity, "site_id": site["site_id"], "site_type": site["site_type"],
                "site_version": site["site_version"], "year": config["heat_year"],
                "geometry_observation_year": site["observation_year"],
                "geometry_observation_date": site.get("observation_date"),
                "site_source_feature_id": site.get("source_feature_id"),
                "dependence_group": groups[i], "site_area_m2": site["geometry"].area,
                "band_start_m": edges[j], "band_end_m": edges[j + 1],
                "is_outer_reference": j == len(bands[i]) - 1,
                "exterior_area_m2": before_clipping, "outside_footprint_area_m2": max(0.0, before_clipping - aoi_area),
                "overlap_assigned_elsewhere_area_m2": max(0.0, aoi_area - analysis_area),
                "analysis_area_m2": analysis_area, "thermal_valid_area_m2": valid_area,
                "thermal_valid_frac": min(1.0, coverage) if coverage is not None else None,
                "thermal_cell_count": len(weights), "lst_mean_c": mean, "lst_weighted_median_c": median,
                "vegetation_frac": float(paired_means[1]) if paired else None,
                "built_frac": float(paired_means[2]) if paired else None,
                "covariate_supported_lst_c": float(paired_means[0]) if paired else None,
                "covariate_supported_area_m2": paired_area,
                "covariate_valid_frac": min(1.0, paired_area / analysis_area) if analysis_area else None,
                "eligible": eligible, "unavailable_reason": reasons,
            })
            if support[key]:
                geometries.append((site["site_id"], edges[j], edges[j + 1], shapely.union_all(support[key])))
        reference = site_rows[-1]
        for row in site_rows:
            value = reference["lst_mean_c"] if reference["eligible"] else None
            row.update(reference_start_m=edges[-2], reference_end_m=edges[-1], reference_lst_mean_c=value,
                       contrast_c=row["lst_mean_c"] - value if row["eligible"] and value is not None else None)
            if row["eligible"] and value is None:
                row["unavailable_reason"] = "outer_reference_unavailable"
        rows.extend(site_rows)
    return rows, geometries


def paired_design(rows, minimum):
    sites = defaultdict(list)
    for row in rows:
        sites[row["site_id"]].append(row)
    pairs = []
    for site_rows in sites.values():
        good = [r for r in site_rows if r["eligible"] and (r["covariate_valid_frac"] or 0) >= minimum]
        reference = next((r for r in good if r["is_outer_reference"]), None)
        if reference is None:
            continue
        for row in good:
            if row["is_outer_reference"]:
                continue
            valid_a, valid_b = row["covariate_supported_area_m2"], reference["covariate_supported_area_m2"]
            pairs.append((row["dependence_group"], row["band_start_m"],
                          row["covariate_supported_lst_c"] - reference["covariate_supported_lst_c"],
                          [row[name] - reference[name] for name in COVARIATES], 2 / (1/valid_a + 1/valid_b)))
    return pairs


def adjusted_association(rows, minimum, config):
    pairs = paired_design(rows, minimum)
    n_groups = len({row[0] for row in pairs})
    if n_groups < config["minimum_independent_groups"]:
        return {"status": "insufficient_covariate_or_spatial_support", "dependence_groups": n_groups,
                "pairs": len(pairs), "contrasts": []}
    groups = sorted({p[0] for p in pairs})
    band_starts = sorted({p[1] for p in pairs})
    group_index = np.array([groups.index(p[0]) for p in pairs])
    y = np.array([p[2] for p in pairs])
    x = np.array([[p[1] == band for band in band_starts] + p[3] for p in pairs])
    weights = np.array([p[4] for p in pairs])
    unadjusted = [np.average(y[x[:, index] == 1], weights=weights[x[:, index] == 1])
                  for index in range(len(band_starts))]

    def fit(w):
        w = np.sqrt(w)
        coefs, _, rank, _ = np.linalg.lstsq(x * w[:, None], y * w, rcond=None)
        return coefs[:len(band_starts)] if rank == x.shape[1] else None

    coefficients = fit(weights)
    if coefficients is None:
        return {"status": "rank_deficient_covariates", "dependence_groups": n_groups,
                "pairs": len(pairs), "contrasts": []}
    rng = np.random.default_rng(config["seed"])
    replicates = []
    for _ in range(config["bootstrap_replicates"]):
        sampled = rng.integers(0, n_groups, n_groups)
        multipliers = np.bincount(sampled, minlength=n_groups)[group_index]
        estimate = fit(weights * multipliers)
        if estimate is not None:
            replicates.append(estimate)
    # Restrict interval publication when resamples are too often singular.
    enough = len(replicates) >= max(100, math.ceil(config["bootstrap_replicates"] * .8))
    interval = np.quantile(replicates, [0.025, 0.975], axis=0) if enough else None
    return {
        "status": "estimated", "dependence_groups": n_groups, "pairs": len(pairs),
        "method": "Weighted within-site contrasts adjusted for built-up and vegetation fractions",
        "bootstrap_successes": len(replicates), "bootstrap_method": "Spatial dependence-group resampling",
        "contrasts": [{"band_start_m": band, "adjusted_contrast_c": float(coef),
                       "unadjusted_same_support_contrast_c": float(unadjusted[i]),
                       "interval_95_c": interval[:, i].tolist() if enough else None}
                      for i, (band, coef) in enumerate(zip(band_starts, coefficients))],
    }


def summarize(rows, scenario, config):
    by_type = {}
    for kind in SITE_TYPES:
        items = [r for r in rows if r["site_type"] == kind]
        descriptive = []
        for start, end in zip(scenario["bands_m"], scenario["bands_m"][1:]):
            valid = [r for r in items if r["band_start_m"] == start and r["contrast_c"] is not None]
            values = [r["contrast_c"] for r in valid]
            descriptive.append({"band_start_m": start, "band_end_m": end, "site_count": len(valid),
                                "independent_groups": len({r["dependence_group"] for r in valid}),
                                "median_site_contrast_c": float(np.median(values)) if values else None})
        by_type[kind] = {"sites_in_profiles": len({r["site_id"] for r in items}), "descriptive": descriptive,
                         "adjusted": adjusted_association(items, scenario["minimum_thermal_coverage"], config)}
    return by_type


def plot_profiles(path, summary, fixture):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(7, 4), layout="constrained")
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    for kind, style in (("lake", "o"), ("vegetation", "s")):
        bands = summary[kind]["descriptive"]
        x = [(row["band_start_m"] + row["band_end_m"]) / 2 for row in bands]
        y = [row["median_site_contrast_c"] for row in bands]
        if any(value is not None for value in y):
            ax.plot(x, y, marker=style, label=kind.capitalize())
    if ax.lines:
        ax.legend()
    else:
        ax.text(.5, .5, "No comparable bands", transform=ax.transAxes, ha="center")
    ax.axhline(0, color="grey", linewidth=.8)
    ax.set_xlabel("Distance band midpoint from site boundary (m)")
    ax.set_ylabel("Median site contrast vs outer band (°C)")
    ax.set_title("Synthetic fixture · land-surface temperature" if fixture else "Land-surface temperature")
    fig.savefig(path, dpi=150)


def blocked(output, reasons, identity=None):
    with staged_output(output) as stage:
        write_json(stage / "cooling_summary.json", {
            **(identity or {}), "feature": "F06", "validation_status": "blocked", "unavailable_reasons": reasons,
        })


def run_cooling(release, site_manifest, config_path, output, review_path=None):
    config = json.loads(config_path.read_text())
    validate_config(config)
    input_manifest = release / "release_manifest.json"
    missing = [reason for path, reason in ((input_manifest, "missing_thermal_release"),
                                           (site_manifest, "missing_dated_site_boundaries")) if not path.is_file()]
    if missing:
        blocked(output, missing)
        return
    manifest, cells, annual, _ = load_release(release)
    identity = {key: manifest[key] for key in ("release_id", "grid_id", "is_fixture")}
    year = config["heat_year"]
    source, sites = load_sites(site_manifest, manifest, year)
    if not sites:
        blocked(output, ["no_dated_site_boundaries"], identity)
        return
    annual = {r["cell_id"]: r for r in annual if int(r["year"]) == year}
    if not any(number(r["thermal_valid_frac"]) for r in annual.values()):
        blocked(output, ["no_thermal_support_for_selected_year"], identity)
        return
    release_sha, site_sha = fingerprint(input_manifest), fingerprint(site_manifest)
    review_sha = None
    verified_covariates = manifest["is_fixture"]
    if not manifest["is_fixture"]:
        if review_path is None or not review_path.is_file():
            blocked(output, ["missing_thermal_and_site_review"], identity)
            return
        review = check_thermal_review(review_path, release_sha, year)
        if review.get("site_manifest_sha256") != site_sha or not review.get("site_evidence"):
            raise ValueError("Site review must bind the exact site manifest and dated evidence")
        review_sha = fingerprint(review_path)
        verified_covariates = (review.get("land_cover_validation_status") == "validated"
                               and bool(review.get("land_cover_evidence")))
    crs = CRS.from_user_input(manifest["crs"])
    if not crs.is_projected or any(axis.unit_name != "metre" for axis in crs.axis_info):
        raise ValueError("Cooling bands require a projected metre CRS")
    project = Transformer.from_crs(4326, crs, always_xy=True).transform
    display = Transformer.from_crs(crs, 4326, always_xy=True).transform
    shapes = np.array([shapely.transform(shape(f["geometry"]), project, interleaved=False)
                       for f in cells], dtype=object)
    footprint = shapely.union_all(shapes)
    shapely.prepare(footprint)
    for site in sites:
        site["geometry"] = shapely.transform(site["geometry"], project, interleaved=False)
        site["site_version"] = source["version"]
    observations = []
    for feature in cells:
        row = annual[feature["properties"]["cell_id"]]
        observations.append({key: number(row[key]) if verified_covariates or key in ("lst_mean_c", "thermal_valid_frac")
                             else None for key in
                             ("lst_mean_c", "thermal_valid_frac", "built_frac", "lulc_valid_frac")})
        observations[-1]["vegetation_frac"] = number(row["veg_frac"]) if verified_covariates else None
        for key in ("thermal_valid_frac", "lulc_valid_frac", "vegetation_frac", "built_frac"):
            value = observations[-1][key]
            if value is not None and not 0 <= value <= 1:
                raise ValueError(f"Invalid cell fraction: {key}")
    rows, mapped, summaries = [], [], {}
    for name, scenario in config["scenarios"].items():
        bands, geom = profiles(sites, shapes, observations, footprint, scenario, identity, config)
        rows.extend({**row, "scenario_id": name} for row in bands)
        summaries[name] = summarize(bands, scenario, config)
        if name == "primary":
            mapped = [{"type": "Feature", "geometry": mapping(shapely.transform(g, display, interleaved=False)),
                       "properties": {**identity, "site_id": sid, "year": year,
                                      "band_start_m": start, "band_end_m": end}}
                      for sid, start, end, g in geom]
    if not rows:
        blocked(output, ["no_sites_meet_area_and_footprint_rules"], identity)
        return
    status = "experimental" if manifest["is_fixture"] else "not_evaluated"
    with staged_output(output) as stage:
        write_csv(stage / "cooling_distance.csv", rows, list(rows[0]))
        write_json(stage / "cooling_bands.geojson", {"type": "FeatureCollection",
                                                    "features": mapped, "attribution": source["attribution"]})
        plot_profiles(stage / "cooling_profiles.png", summaries["primary"], manifest["is_fixture"])
        write_json(stage / "cooling_summary.json", {
            **identity, "feature": "F06", "validation_status": status, "configuration": config,
            "available_site_types": dict(sorted(Counter(s["site_type"] for s in sites).items())),
            "covariates": list(COVARIATES) if verified_covariates else [],
            "elevation_status": "no_validated_elevation_input",
            "results_by_scenario": summaries,
            "overlap_method": "Nearest site boundary to the clipped cell's representative point, ties by site ID",
            "limitations": [
                "Temperature means between cell and band scales assume representative thermal coverage within each cell.",
                "Site footprints and all mapped site interiors are excluded from the exterior comparison.",
                "Observational surface temperature contrasts are confounded by site selection, urban form and terrain.",
                "Adjusted contrasts condition on nearby vegetation and built-up composition.",
                "Sites with intersecting neighborhoods or within one projected block share a dependence group.",
                "The distance bands reflect 300 m input cells. Individual Landsat thermal observations are spatially dependent.",
            ],
        })
        write_json(stage / "cooling_manifest.json", {
            **identity, "feature": "F06", "schema_version": 1, "validation_status": status,
            "configuration_sha256": fingerprint(config_path), "input_manifest_sha256": release_sha,
            "site_manifest_sha256": site_sha, "review_sha256": review_sha,
            "implementation_sha256": fingerprint(__file__),
            "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())},
        })
