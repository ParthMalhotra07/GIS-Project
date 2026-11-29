"""Read-only comparison of Navya's historical denominators to Dayal's canonical cells."""
import argparse
import csv
import json
from pathlib import Path
import re

from gee.prep import shared_contract as c
from gee.prep.release import save, table

YEARS = (2005, 2010, 2015, 2020, 2025)


def counts(path, column, *, full_lattice=False):
    result = {}
    with Path(path).open(encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            cell = row['cell_id']
            match = re.fullmatch(r'r(\d{3})_c(\d{3})', cell)
            if not match or int(match[1]) >= 112 or int(match[2]) >= 110:
                raise ValueError(f'Invalid or out-of-grid cell: {cell}')
            value = int(row[column])
            if cell in result or not 0 <= value <= 100:
                raise ValueError(f'Duplicate cell or invalid denominator: {cell}')
            result[cell] = value
    if full_lattice and set(result) != {f'r{r:03d}_c{col:03d}' for r in range(112) for col in range(110)}:
        raise ValueError('Navya table must contain the full 112 × 110 cell lattice')
    return result


def compare(canonical, observed):
    """Absence from the positive-only canonical table means zero eligible pixels."""
    return [dict(cell_id=cell, canonical_eligible_pixels=canonical.get(cell, 0),
                 navya_eligible_pixels=observed.get(cell, 0),
                 navya_minus_canonical=observed.get(cell, 0) - canonical.get(cell, 0),
                 canonical_cell_present=cell in canonical, navya_cell_present=cell in observed)
            for cell in sorted(canonical.keys() | observed.keys())
            if canonical.get(cell, 0) != observed.get(cell, 0)]


def audit(evidence, output, root=c.ROOT):
    root, evidence, output = map(Path, (root, evidence, output))
    canonical_path = evidence / 'cell_eligibility.csv'
    canonical = counts(canonical_path, 'eligible_pixel_count')
    grid, geometry = c.load(root)
    computed = c.cell_counts(c.eligible_pixels(grid, geometry))
    recomputed = {f'r{r:03d}_c{col:03d}': int(computed[r, col])
                  for r in range(computed.shape[0]) for col in range(computed.shape[1]) if computed[r, col] > 0}
    if canonical != recomputed:
        raise ValueError('Published canonical cell table differs from the accepted pixel-centre contract')
    prior_path = root / 'results/change/phase1/navya_denominator_differences.csv'
    with prior_path.open(encoding='utf-8', newline='') as f:
        prior = list(csv.DictReader(f))
    all_differences, summaries, sources = [], [], {}
    patterns = []
    for year in YEARS:
        path = root / f'results/thermal/cell_stats_{year}.csv'
        observed = counts(path, 'eligible_pixels', full_lattice=True)
        differences = compare(canonical, observed)
        expected = {(row['cell_id'], int(row['grid_eligible']), int(row['navya_eligible']))
                    for row in prior if int(row['year']) == year}
        actual = {(row['cell_id'], row['canonical_eligible_pixels'], row['navya_eligible_pixels']) for row in differences}
        patterns.append(actual)
        summaries.append(dict(year=year, canonical_total=sum(canonical.values()), navya_total=sum(observed.values()),
                              navya_minus_canonical=sum(observed.values()) - sum(canonical.values()),
                              differing_cells=len(differences), absolute_cell_count_difference=sum(
                                  abs(row['navya_minus_canonical']) for row in differences),
                              canonical_nonempty_cells=sum(n > 0 for n in canonical.values()),
                              navya_nonempty_cells=sum(n > 0 for n in observed.values()),
                              navya_lattice_rows=len(observed), matches_prior_difference_table=actual == expected))
        all_differences.extend(dict(year=year, **row) for row in differences)
        sources[str(path.relative_to(root))] = c.sha256(path)
    output.mkdir(parents=True, exist_ok=True)
    table(output / 'navya_denominator_differences.csv', all_differences)
    table(output / 'navya_denominator_summary.csv', summaries)
    result = dict(status='mismatch_confirmed', cause_status='unresolved', requirement_complete=False,
                  canonical_source=str(canonical_path.relative_to(root)),
                  canonical_sha256=c.sha256(canonical_path), source_table_sha256=sources,
                  prior_difference_source=str(prior_path.relative_to(root)), prior_difference_sha256=c.sha256(prior_path),
                  years=summaries, year_cell_differences=len(all_differences),
                  same_difference_pattern_all_years=all(pattern == patterns[0] for pattern in patterns),
                  cause_evidence='Table comparison confirms the discrepancy; it cannot identify the generating mask method.',
                  integration_status='blocked for reuse of historical Navya denominators pending explicit reconciliation',
                  preserved='No thermal tables, masks, raster exports, AOI, class codes or consumer analyses changed')
    probe_path = output / 'legacy_ee_probe.json'
    if probe_path.exists():
        probe = json.loads(probe_path.read_text(encoding='utf-8'))
        same_inputs = all(probe.get(key) == value for key, value in {
            'navya_stats_sha256': c.sha256(root / 'gee/thermal/stats.py'),
            'aoi_sha256': c.sha256(root / 'config/aoi.geojson'),
            'grid_sha256': c.sha256(root / 'config/grid.json'),
            'canonical_sha256': c.sha256(canonical_path),
            'navya_table_sha256': sources['results/thermal/cell_stats_2005.csv'],
        }.items())
        result.update(legacy_probe_evidence='legacy_ee_probe.json', legacy_probe_current_inputs=same_inputs,
                      legacy_method_reproduced=same_inputs and probe.get('legacy_expression_matches_all_navya_cells', False))
        if same_inputs:
            result['cause_evidence'] = probe['interpretation']
    save(output / 'navya_denominator_reconciliation.json', result)
    print(json.dumps(summaries, indent=2))
    return result


def legacy_probe(ee, output, root=c.ROOT):
    """Reproduce only the eligibility expression in committed Navya stats code.

    No imagery, export task, asset, thermal table or teammate code is mutated.
    Require exact per-cell agreement, not just a matching total, for attribution.
    """
    root, output = Path(root), Path(output)
    grid, geometry = c.load(root)
    geojson = json.loads((root / 'config/aoi.geojson').read_text(encoding='utf-8'))
    projection = ee.Projection(grid['crs'], grid['transform'])
    original_aoi = ee.FeatureCollection(geojson).geometry()
    planar_aoi = ee.Geometry(geometry, None, False)
    def cells():
        def make_row(row):
            def make_cell(col):
                x = ee.Number(grid['transform'][2]).add(ee.Number(col).multiply(300))
                north = ee.Number(grid['transform'][5]).subtract(ee.Number(row).multiply(300))
                geom = ee.Geometry.Rectangle([x, north.subtract(300), x.add(300), north],
                                             proj=ee.Projection(grid['crs']), geodesic=False)
                cell_id = ee.String('r').cat(ee.Number(row).format('%03d')).cat('_c').cat(ee.Number(col).format('%03d'))
                return ee.Feature(geom, {'cell_id': cell_id})
            return ee.List.sequence(0, 109).map(make_cell)
        return ee.FeatureCollection(ee.List.sequence(0, 111).map(make_row).flatten())
    lattice = cells()
    cases = [('legacy_default_geometry_clip_intersection', original_aoi, None),
             ('explicit_nongeodesic_clip_intersection', planar_aoi, None),
             ('canonical_inverse_centres_full_cells', planar_aoi, c.ee_eligible(ee, grid, geometry))]
    observed = counts(root / 'results/thermal/cell_stats_2005.csv', 'eligible_pixels', full_lattice=True)
    canonical = counts(output.parent / 'cell_eligibility.csv', 'eligible_pixel_count')
    records, totals, values_by_case = [], [], {}
    for name, aoi, image in cases:
        if image is None:
            image = ee.Image.constant(1).rename('eligible').reproject(projection).clip(aoi).unmask(0, sameFootprint=False)
            selected = lattice.map(lambda feature: feature.setGeometry(feature.geometry().intersection(aoi, 1)))
        else:
            selected = lattice
        # Same mean+sum combined, unweighted reducer used by _real_cell_stats.
        reducer = ee.Reducer.mean().combine(ee.Reducer.sum(), sharedInputs=True).unweighted()
        # Navya's original input has multiple bands, giving band-prefixed output
        # properties. Keep that behavior; a single-band input names these mean/sum.
        image = image.addBands(image.rename('diagnostic_duplicate'))
        reduced = image.reduceRegions(collection=selected, reducer=reducer, crs=grid['crs'],
                                      crsTransform=grid['transform'], tileScale=4)
        interior = ee.Feature(reduced.filter(ee.Filter.eq('cell_id', 'r050_c050')).first()).toDictionary().getInfo()
        if interior.get('eligible_sum') != 100:
            raise ValueError('Probe reducer schema/interior denominator failed; no causal conclusion is valid')
        pairs = reduced.reduceColumns(ee.Reducer.toList(2), ['cell_id', 'eligible_sum']).getInfo()['list']
        values = {cell: int(value or 0) for cell, value in pairs}
        # Empty intersections can be omitted by reductions; represent them explicitly.
        values = {cell: values.get(cell, 0) for cell in observed}
        values_by_case[name] = values
        totals.append(dict(case=name, total=sum(values.values()),
                           cells_differing_from_navya=len(compare(observed, values)),
                           cells_differing_from_canonical=len(compare(canonical, values))))
        records.extend(dict(case=name, cell_id=cell, eligible_pixels=n) for cell, n in sorted(values.items()))
        print('Legacy eligibility probe:', totals[-1], flush=True)
    table(output / 'legacy_ee_cell_counts.csv', records)
    legacy_matches = values_by_case[cases[0][0]] == observed
    planar_matches = all(values_by_case[cases[1][0]][cell] == canonical.get(cell, 0) for cell in observed)
    canonical_matches = all(values_by_case[cases[2][0]][cell] == canonical.get(cell, 0) for cell in observed)
    reproduced = legacy_matches and canonical_matches
    record = dict(status='legacy_method_reproduced' if reproduced else 'unresolved',
                  cause_status='unresolved_at_individual_operation_level', requirement_complete=False,
                  comparisons=totals, original_aoi=original_aoi.getInfo(), explicit_nongeodesic_aoi=planar_aoi.getInfo(),
                  legacy_expression_matches_all_navya_cells=legacy_matches,
                  nongeodesic_expression_matches_canonical=planar_matches,
                  canonical_ee_expression_matches_local=canonical_matches,
                  navya_stats_source='gee/thermal/stats.py', navya_stats_sha256=c.sha256(root / 'gee/thermal/stats.py'),
                  aoi_sha256=c.sha256(root / 'config/aoi.geojson'), grid_sha256=c.sha256(root / 'config/grid.json'),
                  canonical_sha256=c.sha256(output.parent / 'cell_eligibility.csv'),
                  navya_table_sha256=c.sha256(root / 'results/thermal/cell_stats_2005.csv'),
                  interpretation=('The committed AOI clip/intersection and unweighted reduction path reproduces every historical Navya denominator. '
                                  'The canonical inverse-centre mask on full cells reproduces Dayal. '
                                  'Changing geodesics alone does not establish the complete cause; remaining geometry/rasterization effects are unresolved.'
                                  if reproduced else 'The tested expressions do not reproduce the historical discrepancy; no cause is established.'),
                  historical_tables_corrected=False, downstream_rerun_required=True)
    save(output / 'legacy_ee_probe.json', record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, default=c.ROOT / 'results/prep/shared_contract_v2')
    parser.add_argument('--probe-legacy-ee', action='store_true')
    args = parser.parse_args()
    output = args.evidence_dir / 'reconciliation_v1'
    audit(args.evidence_dir, output)
    if args.probe_legacy_ee:
        import ee
        config = json.loads((c.ROOT / 'config/earthengine.json').read_text(encoding='utf-8'))
        ee.Initialize(project=config['project'])
        legacy_probe(ee, output)
        audit(args.evidence_dir, output)


if __name__ == '__main__':
    main()
