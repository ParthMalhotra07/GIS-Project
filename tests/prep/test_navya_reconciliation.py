"""Real table reconciliation and synthetic malformed-input/manifest fixtures."""
import csv
import json

import pytest

from gee.prep import navya_reconciliation as n, release, shared_contract as c


def test_all_five_real_navya_tables_reproduce_recorded_mismatch(tmp_path):
    evidence = c.ROOT / 'results/prep/shared_contract_v2'
    before = {str(year): c.sha256(c.ROOT / f'results/thermal/cell_stats_{year}.csv') for year in n.YEARS}
    result = n.audit(evidence, tmp_path)
    assert result['status'] == 'mismatch_confirmed'
    assert result['cause_status'] == 'unresolved' and result['requirement_complete'] is False
    assert result['year_cell_differences'] == 230 and result['same_difference_pattern_all_years']
    for row in result['years']:
        assert row['canonical_total'] == 1202707
        assert row['navya_total'] == 1202711
        assert row['differing_cells'] == 46 and row['navya_minus_canonical'] == 4
        assert row['absolute_cell_count_difference'] == 230
        assert row['navya_lattice_rows'] == 12320 and row['matches_prior_difference_table']
    with (tmp_path / 'navya_denominator_differences.csv').open() as f:
        differences = list(csv.DictReader(f))
    assert len(differences) == 230
    example = next(row for row in differences if row['year'] == '2005' and row['cell_id'] == 'r000_c021')
    assert example['canonical_eligible_pixels'] == '0' and example['navya_eligible_pixels'] == '4'
    assert before == {str(year): c.sha256(c.ROOT / f'results/thermal/cell_stats_{year}.csv') for year in n.YEARS}


@pytest.mark.parametrize('rows', [
    'r000_c001,4\nr000_c001,5\n', 'r112_c000,4\n', 'r000_c110,4\n', 'r000_c001,101\n',
])
def test_malformed_denominators_fail_instead_of_silently_joining(tmp_path, rows):
    path = tmp_path / 'fixture.csv'
    path.write_text('cell_id,eligible_pixels\n' + rows)
    with pytest.raises(ValueError):
        n.counts(path, 'eligible_pixels')


def test_manifest_evidence_links_preserve_verified_fields_and_reject_stale_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(release, 'ROOT', tmp_path)
    evidence = tmp_path / 'results/prep/fixture_v2'
    directory = evidence / 'primary/2020'
    run = dict(year=2020, variant='primary', sensors={'LANDSAT_8': 2}, producing_commit='fixture',
               asset_ids={'stack': 'projects/fixture/assets/stack_2020'})
    record = dict(producing_commit='fixture', tiffs={'stack': {'sha256': 'fixture-sha'}},
                  coverage=[dict(domain=domain, valid_fraction=value) for domain, value in
                            [('optical', .9), ('thermal', .8), ('optical_thermal_joint', .7)]])
    release.save(directory / 'run.json', run)
    release.save(directory / 'validation_real.json', record)
    release.save(directory / 'scenes.json', [{'LANDSAT_PRODUCT_ID': 'fixture-id', 'acquisition_utc': '2020-02-01'}])
    for name in ['scene_summary.csv', 'coverage.csv']:
        (evidence / name).write_text('fixture\n')
    path = tmp_path / 'manifests/dayal_fixture_v2.csv'
    path.parent.mkdir()
    original = dict(year=2020, variant='primary', product='stack', asset_uri=run['asset_ids']['stack'],
                    commit='fixture', sha256='fixture-sha', status='producer_verified')
    release.table(path, [original])
    release.link_evidence(evidence)
    with path.open() as f:
        linked, = list(csv.DictReader(f))
    assert all(linked[key] == str(value) for key, value in original.items())
    assert json.loads(linked['sensor_scene_counts_json']) == {'LANDSAT_8': 2}
    assert linked['optical_valid_fraction'] == '0.9' and linked['thermal_valid_fraction'] == '0.8'
    assert linked['joint_valid_fraction'] == '0.7'
    assert json.loads((tmp_path / linked['scene_inventory_path']).read_text())[0]['LANDSAT_PRODUCT_ID'] == 'fixture-id'
    linked['commit'] = 'wrong-fixture'
    release.table(path, [linked])
    before = path.read_bytes()
    with pytest.raises(ValueError, match='producer verification'):
        release.link_evidence(evidence)
    assert path.read_bytes() == before


def test_scene_summary_reports_missing_april_without_widening_and_rejects_may():
    run = dict(year=2010, variant='primary', scene_count=1, dates=['2010-01-01', '2010-05-01'])
    row = release.scene_summary(run, [{'acquisition_utc': '2010-03-29T04:55:37+00:00'}])
    assert row['april_scenes'] == 0 and row['missing_months'] == '01,02,04'
    with pytest.raises(ValueError, match='outside the fixed window'):
        release.scene_summary(run, [{'acquisition_utc': '2010-05-01T00:00:00+00:00'}])
