"""Synthetic/mocked Phase 2 regression checks; never real export evidence."""
import csv
import json
import numpy as np
import pytest
from gee.prep import pilot, phase2


def test_season_and_ids_change_year_without_changing_contract():
    grid,_=pilot.contract();snapshot=json.dumps(grid,sort_keys=True)
    assert pilot.season_for(2015,grid)==('2015-01-01','2015-04-01')
    assert pilot.season_for(2020,grid)==('2020-01-01','2020-04-01')
    assert pilot.ids_for('projects/test-project/assets','v2',2015)['stack'].endswith('/v2/stack_2015')
    assert json.dumps(grid,sort_keys=True)==snapshot
    for year in [2005,2010,2025]:
        with pytest.raises(ValueError):pilot.season_for(year,grid)


def test_2015_filter_graph_uses_recorded_month_day_window():
    import ee
    from ee import apitestcase
    case=apitestcase.ApiTestCase();case.setUp()
    try:
        g,a=pilot.contract()
        graph=pilot.select_collection(ee,ee.Geometry(a['features'][0]['geometry'],None,False),g,2015).serialize()
        assert '2015-01-01' in graph and '2015-04-01' in graph and 'L2SP' in graph
        assert '2015-04-30' not in graph
    finally:case.tearDown()


def test_smoke_retains_negative_reflectance_and_separate_thermal_mask():
    assert phase2.derived_values(-0.1,0.3,None)=={'smoke_ndvi':pytest.approx(2.0),'smoke_lst_c':None}
    assert phase2.derived_values(0.2,0.3,None)['smoke_ndvi']==pytest.approx(0.2)
    assert phase2.derived_values(0.1,-0.1,300)=={'smoke_ndvi':None,'smoke_lst_c':pytest.approx(26.85)}


def test_evidence_upsert_keeps_other_years_versions_and_columns(tmp_path):
    p=tmp_path/'evidence.csv'
    phase2.merge_records(p,[dict(year=2020,version='v1',value='rejected',note='preserve'),
                           dict(year=2020,version='v2',value='old')],['year','version'])
    phase2.merge_records(p,[dict(year=2015,version='v2',value='new'),
                           dict(year=2020,version='v2',value='verified')],['year','version'])
    rows=list(csv.DictReader(p.open()))
    assert len(rows)==3
    assert rows[0]['note']=='preserve' and rows[0]['value']=='rejected'
    assert rows[1]['value']=='verified' and rows[2]['year']=='2015'


def test_year_specific_tiff_validation_and_grid_mismatch(tmp_path):
    from tests.prep.test_pilot import write_pair
    import rasterio
    from affine import Affine
    write_pair(tmp_path)
    for name in ['stack','qa']:(tmp_path/f'{name}_2020.tif').rename(tmp_path/f'{name}_2015.tif')
    result=pilot.validate_pair(tmp_path,2,year=2015)
    assert result['stack']['width']==400
    with rasterio.open(tmp_path/'stack_2015.tif','r+') as s:s.transform=Affine(30,0,785670,0,-30,1430340)
    with pytest.raises(AssertionError,match='transform'):pilot.validate_pair(tmp_path,2,year=2015)


def test_qa_unit_mismatch_is_rejected(tmp_path):
    import rasterio
    from tests.prep.test_pilot import write_pair
    write_pair(tmp_path)
    with rasterio.open(tmp_path/'qa_2020.tif','r+') as ds:ds.update_tags(1,units='kelvin')
    with pytest.raises(AssertionError,match='QA unit'):pilot.validate_pair(tmp_path,2)


def test_checksum_records_are_year_specific_and_require_both_products(tmp_path):
    import hashlib
    for year in [2015,2020]:
        for product in ['stack','qa']:(tmp_path/f'{product}_{year}.tif').write_bytes(f'{product}-{year}'.encode())
    hashes=pilot.raster_checksums(tmp_path,2015)
    assert set(hashes)=={'stack_2015.tif','qa_2015.tif'}
    assert hashes['stack_2015.tif']==hashlib.sha256(b'stack-2015').hexdigest()
    (tmp_path/'qa_2015.tif').unlink()
    with pytest.raises(FileNotFoundError):pilot.raster_checksums(tmp_path,2015)
