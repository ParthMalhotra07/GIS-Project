"""SYNTHETIC fixtures only; annual real results are under phase3/ separately."""
from affine import Affine
import numpy as np
import pytest
import rasterio
from shapely.geometry import box, mapping

from analysis.change.grid import Grid,cells
from analysis.change.hotspots import (aggregate_year,bh_adjust,celsius_to_kelvin,
    hotspot_flag,infer_year,persistence,queen_weights,upper_tail)


def synthetic_cells(n=5):
    grid=Grid('SYNTHETIC_GRID','SYNTHETIC_AOI','EPSG:32643',Affine(30,0,776640,0,-30,1433340),n*10,n*10)
    return cells(grid,np.ones(grid.shape,dtype=bool))


def synthetic_rows(features,year=2020,constant=False):
    result=[]
    for feature in features:
        p=feature['properties']; row=p['cell_row']; col=p['cell_col']
        c=25. if constant else 25.+.1*row+.03*col+(12 if 1<=row<=3 and 1<=col<=3 else 0)
        result.append(dict(year=year,cell_id=p['cell_id'],eligible_pixel_count=100,valid_pixel_count=100,valid_fraction=1.,
                           mean_c=c,mean_k=c+273.15,coverage_eligible=True,eligibility_status='eligible',coverage_reason='',
                           test_valid=False,inference_status='not_tested',inference_reason='',g_observed=None,z=None,
                           p_upper=None,q_bh=None,hot=None,exceedance_count=None))
    return result


def test_celsius_kelvin_once_and_missing():
    assert celsius_to_kelvin(30)==303.15
    assert celsius_to_kelvin(0)==273.15
    for value in (-9999,None,np.nan,np.inf): assert celsius_to_kelvin(value) is None


def test_lst_masks_nodata_and_boundary_denominator(tmp_path):
    grid=Grid('SYNTHETIC','SYNTHETIC','EPSG:32643',Affine(30,0,776640,0,-30,1433340),20,10)
    eligible=np.zeros(grid.shape,dtype=bool); eligible[:4]=True
    features=cells(grid,eligible)
    values=np.full(grid.shape,-9999,dtype='float32'); values[:2]=30
    values[0,10]=np.nan
    path=tmp_path/'SYNTHETIC_LST.tif'
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
        with rasterio.open(path,'w',driver='GTiff',width=20,height=10,count=1,dtype='float32',crs=grid.crs,transform=grid.affine,nodata=-9999) as dst:
            dst.write(values,1); dst.set_band_description(1,'lst_c')
            mask=np.ones(grid.shape,dtype='uint8')*255; mask[0,11]=0; dst.write_mask(mask)
    rows=aggregate_year(2020,path,grid,features,eligible)
    assert rows[0]['eligible_pixel_count']==40 and rows[0]['valid_pixel_count']==20
    assert rows[0]['valid_fraction']==.5 and rows[0]['coverage_eligible']
    assert rows[0]['mean_c']==30 and rows[0]['mean_k']==303.15
    assert rows[1]['valid_pixel_count']==18 and rows[1]['valid_fraction']==.45
    assert not rows[1]['coverage_eligible'] and rows[1]['mean_k'] is None


def test_upper_tail_known_samples_includes_ties_and_orientation():
    sims=np.array([[.1,.4],[.2,.2],[.3,.5],[.4,.3]])
    p,counts=upper_tail([.3,.4],sims)
    assert counts.tolist()==[2,2] and p.tolist()==[.6,.6]
    with pytest.raises(ValueError): upper_tail([.3,.4],sims.T)


def test_bh_hand_calculation_and_positive_z_rule():
    assert np.allclose(bh_adjust([.01,.04,.03,.002]),[.02,.04,.04,.008],rtol=0,atol=1e-14)
    assert hotspot_flag(1,.05) is True
    assert hotspot_flag(-1,.001) is False
    assert hotspot_flag(0,.001) is False
    assert hotspot_flag(None,.001) is None
    assert hotspot_flag(1,None) is None
    assert len(bh_adjust([]))==0


def test_queen_includes_corner_and_no_self_before_star():
    features=synthetic_cells(3); geometry={f['properties']['cell_id']:__import__('shapely').geometry.shape(f['geometry']) for f in features}
    ids=sorted(geometry); w=queen_weights(ids,geometry)
    assert set(w.neighbors['r000_c000'])=={'r000_c001','r001_c000','r001_c001'}
    assert len(w.neighbors['r001_c001'])==8
    assert np.all(w.sparse.diagonal()==0)


def test_hot_cluster_direction_self_and_shuffling_invariance():
    features=synthetic_cells(5); rows=synthetic_rows(features)
    first,audit,sample=infer_year(rows,features,permutations=99,seed=42)
    shuffled=list(rows); np.random.default_rng(7).shuffle(shuffled)
    repeated,other,_=infer_year(shuffled,list(reversed(features)),permutations=99,seed=42)
    assert first==repeated and audit['ordered_ids']==other['ordered_ids']
    assert audit['self_inclusion_verified'] and audit['sim_shape']==[99,25]
    assert sample['weights_with_self'].count(sample['cell_id'])==1
    center=next(r for r in first if r['cell_id']=='r002_c002')
    corner=next(r for r in first if r['cell_id']=='r000_c000')
    assert center['z']>0 and corner['z']<0
    assert center['p_upper']<corner['p_upper']
    # No brittle requirement that a random permutation fixture must pass BH.


def test_island_exclusion_and_disconnected_components():
    features=synthetic_cells(3)
    island=dict(properties=dict(features[0]['properties'],cell_id='r020_c020',cell_row=20,cell_col=20),geometry=mapping(box(782640,1427040,782940,1427340)))
    rows=synthetic_rows([*features,island])
    result,audit,_=infer_year(rows,[*features,island],permutations=19)
    excluded=next(r for r in result if r['cell_id']=='r020_c020')
    assert excluded['hot'] is None and not excluded['test_valid']
    assert excluded['inference_reason']=='island_no_queen_neighbours'
    assert audit['island_ids']==['r020_c020'] and 'r020_c020' not in audit['ordered_ids']


def test_empty_constant_and_too_few_are_not_nonhotspots():
    rows,audit,_=infer_year([],[],permutations=9)
    assert rows==[] and audit['status']=='no_eligible_cells'
    features=synthetic_cells(3)
    rows,audit,_=infer_year(synthetic_rows(features,constant=True),features,permutations=9)
    assert audit['status']=='constant_temperature'
    assert all(r['hot'] is None and not r['test_valid'] for r in rows)
    rows,audit,_=infer_year(synthetic_rows(features[:2]),features[:2],permutations=9)
    assert audit['status']=='too_few_cells' and all(r['hot'] is None for r in rows)


def test_complete_neighbourhood_zero_analytical_variance_is_untested():
    features=synthetic_cells(3)
    rows,_,_=infer_year(synthetic_rows(features),features,permutations=19)
    center=next(r for r in rows if r['cell_id']=='r001_c001')
    assert not center['test_valid'] and center['hot'] is None


@pytest.mark.parametrize('hot_years,expected',[(2,False),(3,True)])
def test_persistence_requires_three_of_five(hot_years,expected):
    rows=[dict(cell_id='SYNTHETIC',year=year,coverage_eligible=True,test_valid=True,hot=j<hot_years) for j,year in enumerate((2005,2010,2015,2020,2025))]
    result=persistence(rows,['SYNTHETIC'])[0]
    assert result['eligible_years']==5 and result['tested_years']==5
    assert result['hot_years']==hot_years and result['persistent'] is expected


def test_missing_or_untested_year_persistence_is_null():
    rows=[dict(cell_id='SYNTHETIC',year=year,coverage_eligible=True,test_valid=True,hot=True) for year in (2005,2010,2015,2020,2025)]
    rows[0]['test_valid']=False; rows[0]['hot']=None
    result=persistence(rows,['SYNTHETIC'])[0]
    assert result['eligible_years']==5 and result['tested_years']==4 and result['hot_years']==4 and result['persistent'] is None
    assert persistence(rows[1:],['SYNTHETIC'])[0]['persistent'] is None


def test_disconnected_components_keep_one_annual_population():
    from shapely.affinity import translate
    from shapely.geometry import shape
    first=synthetic_cells(3); second=[]
    for feature in first:
        p=feature['properties']; row=p['cell_row']+10; col=p['cell_col']+10
        second.append(dict(properties=dict(p,cell_id=f'r{row:03d}_c{col:03d}',cell_row=row,cell_col=col),
                           geometry=mapping(translate(shape(feature['geometry']),xoff=3000,yoff=-3000))))
    features=first+second
    rows,audit,_=infer_year(synthetic_rows(features),features,permutations=19)
    assert audit['components']==2 and audit['island_ids']==[]
    assert len(audit['ordered_ids'])==18 and all(r['test_valid'] for r in rows)


def test_no_valid_lst_is_explicitly_excluded(tmp_path):
    grid=Grid('SYNTHETIC','SYNTHETIC','EPSG:32643',Affine(30,0,776640,0,-30,1433340),10,10)
    eligible=np.ones(grid.shape,dtype=bool); features=cells(grid,eligible)
    path=tmp_path/'SYNTHETIC_NODATA.tif'
    with rasterio.open(path,'w',driver='GTiff',width=10,height=10,count=1,dtype='float32',
                       transform=grid.affine,crs=grid.crs,nodata=-9999) as dst:
        dst.write(np.full(grid.shape,-9999,dtype='float32'),1); dst.set_band_description(1,'lst_c')
    row=aggregate_year(2020,path,grid,features,eligible)[0]
    assert row['valid_pixel_count']==0 and row['valid_fraction']==0
    assert row['mean_c'] is None and row['mean_k'] is None
    assert row['coverage_reason']=='no_valid_lst' and row['hot'] is None
