"""SYNTHETIC Phase 2 fixtures; no generated fixture output is real analysis."""
import csv
import json
from types import SimpleNamespace

from affine import Affine
import numpy as np
import pytest
import rasterio
from shapely.geometry import box

from analysis.change.grid import Grid
from analysis.change.lulc_inputs import YEARS, class_validity
from analysis.change.transitions import (PAIRS, analyze, builtup_summary, pixel_area_km2,
    reconcile, tables, transition_counts, validate_outputs, write_csv)


def test_independent_transition_toy():
    old=np.array([1,2,3,4]); new=np.array([1,1,3,4])
    matrix,start,end,n=transition_counts(old,new,np.ones(4,dtype=bool))
    expected=np.array([[1,0,0,0],[1,0,0,0],[0,0,1,0],[0,0,0,1]])
    assert np.array_equal(matrix,expected) and n==4
    assert reconcile(matrix,start,end,n,.0009)['unchanged_n_pixels']==3
    assert builtup_summary(matrix,2015,2020,.0009)['gross_gain_n_pixels']==1


def test_all_16_combinations_known_counts_and_fixed_order():
    old=np.repeat([1,2,3,4],4); new=np.tile([1,2,3,4],4)
    matrix,start,end,n=transition_counts(old,new,np.ones(16,dtype=bool))
    assert np.array_equal(matrix,np.ones((4,4),dtype='int64'))
    assert start.tolist()==end.tolist()==[4]*4 and n==16
    reconcile(matrix,start,end,n,.0009)


def test_nodata_and_raster_masks_exclude_both_sides():
    old=np.array([1,0,2,3,4,1]); new=np.array([1,2,0,3,4,2])
    old_mask=np.array([255,255,255,0,255,255]); new_mask=np.array([255,255,255,255,0,255])
    matrix,_,_,n=transition_counts(old,new,np.ones(6,dtype=bool),old_mask=old_mask,new_mask=new_mask)
    assert n==2 and matrix[0,0]==1 and matrix[0,1]==1 and matrix.sum()==2


@pytest.mark.parametrize('invalid',[5,-1,1.5,float('nan'),float('inf')])
def test_invalid_unmasked_class_is_rejected_without_recoding(invalid):
    with pytest.raises(ValueError,match='Unexpected unmasked'):
        class_validity(np.array([1,invalid]),[255,255])
    assert class_validity(np.array([1,invalid]),[255,0]).tolist()==[True,False]


def test_masked_array_mask_is_honoured():
    array=np.ma.array([1,2,3],mask=[False,True,False])
    matrix,_,_,n=transition_counts(array,[1,1,3],np.ones(3,dtype=bool))
    assert n==2 and matrix[1,0]==0


def test_simultaneous_builtup_gains_losses_and_zero_start():
    matrix,*_=transition_counts([1,1,2,3],[2,1,1,1],np.ones(4,dtype=bool))
    summary=builtup_summary(matrix,2015,2020,.0009)
    assert summary['gross_gain_n_pixels']==2 and summary['gross_loss_n_pixels']==1
    assert summary['net_change_n_pixels']==1
    assert summary['start_builtup_n_pixels']==2 and summary['end_builtup_n_pixels']==3
    assert summary['annual_net_change_km2']==pytest.approx(.00018)
    assert summary['percent_change_from_start']==50
    matrix,*_=transition_counts([2,3],[1,3],np.ones(2,dtype=bool))
    assert builtup_summary(matrix,2005,2025,.0009)['percent_change_from_start'] is None


def test_empty_comparison_has_no_data_status_and_missing_rates():
    matrix,start,end,n=transition_counts([0,1],[1,0],np.ones(2,dtype=bool))
    summary=builtup_summary(matrix,2015,2020,.0009)
    assert n==0 and matrix.sum()==0 and summary['status']=='no_data'
    assert summary['annual_net_change_km2'] is None and summary['percent_change_from_start'] is None
    assert reconcile(matrix,start,end,n,.0009)['status']=='no_data'


def fixture_sources(tmp_path, *, shift_year=None, masked_year=None, invalid_year=None):
    grid=Grid('SYNTHETIC_30M','SYNTHETIC_AOI','EPSG:32643',Affine(30,0,776640,0,-30,1433340),9,7)
    sources={}; arrays={}
    for index,year in enumerate(YEARS):
        data=((np.arange(63).reshape(7,9)+index)%4+1).astype('uint8')
        if year==invalid_year: data[0,0]=0
        arrays[year]=data
        path=tmp_path/f'SYNTHETIC_{year}.tif'
        affine=Affine(30,0,776655,0,-30,1433340) if year==shift_year else grid.affine
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
            with rasterio.open(path,'w',driver='GTiff',height=7,width=9,count=1,dtype='uint8',
                               transform=affine,crs=grid.crs,nodata=0) as target:
                target.write(data,1); target.set_band_description(1,'class_id')
                mask=np.ones((7,9),dtype='uint8')*255
                if year==masked_year: mask[0,1]=0
                target.write_mask(mask)
        sources[year]=path
    return grid,sources,arrays,box(77,12,79,14)


def test_windowed_matches_direct_and_pair_vs_common(tmp_path):
    grid,sources,arrays,aoi=fixture_sources(tmp_path,invalid_year=2005,masked_year=2010)
    result=analyze(sources,grid,aoi,block_size=3)
    direct=analyze(sources,grid,aoi,block_size=100)
    assert result['eligible_n_pixels']==63 and result['all_years_common_n_pixels']==61
    assert result['pairs'][2015,2020]['n_pixels']==63
    assert result['pairs'][2005,2010]['n_pixels']==61
    for pair in PAIRS:
        assert np.array_equal(result['pairs'][pair]['matrix'],direct['pairs'][pair]['matrix'])
    # An independent Python loop verifies all direct matrix entries for this pair.
    expected=np.zeros((4,4),dtype='int64')
    for old,new in zip(arrays[2015].flat,arrays[2020].flat): expected[int(old)-1,int(new)-1]+=1
    assert np.array_equal(result['pairs'][2015,2020]['matrix'],expected)
    for year in YEARS: assert result['common_class_counts'][year].sum()==61
    output=tables(result,grid,'SYNTHETIC','SYNTHETIC_TEST','fixture')
    assert len(output['transitions'])==80 and len(output['class_area'])==60
    assert all(r['scope']=='fixture' for r in output['transitions'])


def test_windowed_analysis_rejects_shifted_input(tmp_path):
    grid,sources,_,aoi=fixture_sources(tmp_path,shift_year=2020)
    with pytest.raises(ValueError,match='affine'): analyze(sources,grid,aoi,block_size=3)


def test_deteminant_and_units_rejected_when_incompatible():
    valid=SimpleNamespace(crs='EPSG:32643',affine=Affine(30,0,0,0,-30,0))
    assert pixel_area_km2(valid)==.0009
    for crs,affine in [('EPSG:4326',valid.affine),('EPSG:32643',Affine(60,0,0,0,-30,0)),
                       ('EPSG:32643',Affine(30,1,0,0,-30,0)),('EPSG:2263',valid.affine)]:
        with pytest.raises(ValueError): pixel_area_km2(SimpleNamespace(crs=crs,affine=affine))


def test_persisted_tables_reopen_and_tampering_detected(tmp_path):
    from analysis.change.grid import fingerprint
    grid,sources,_,aoi=fixture_sources(tmp_path)
    result=analyze(sources,grid,aoi,block_size=4)
    folder=tmp_path/'SYNTHETIC_OUTPUT'; folder.mkdir()
    for name,rows in tables(result,grid,'SYNTHETIC','SYNTHETIC','fixture').items(): write_csv(folder/(name+'.csv'),rows)
    run=dict(pixel_area_km2=.0009,output_sha256={p.name:fingerprint(p) for p in folder.glob('*.csv')})
    (folder/'run.json').write_text(json.dumps(run))
    assert validate_outputs(folder)['reopened']
    with (folder/'transitions.csv').open('a') as stream: stream.write('\n')
    with pytest.raises(ValueError,match='bytes differ'): validate_outputs(folder)


def test_reconciliation_detects_false_marginals():
    matrix,start,end,n=transition_counts([1,2],[1,1],np.ones(2,dtype=bool))
    start[0]+=1
    with pytest.raises(ValueError,match='reconciliation failed'): reconcile(matrix,start,end,n,.0009)
