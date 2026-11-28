"""SYNTHETIC fixtures only. Real validation lives in results/change/phase1/."""
import json
import random

from affine import Affine
import numpy as np
import pytest
from rasterio.io import MemoryFile
from shapely.geometry import box, shape, Polygon

from analysis.change.coverage import coverage, raster_validity, valid_pixels
from analysis.change.grid import Grid, cell_id, cells, check_alignment, eligible_pixels, pixel_to_cell, select_window, write_cells
from analysis.change.validate import validate


def fixture_grid(width=20,height=20):
    return Grid('SYNTHETIC_30M','SYNTHETIC_AOI','EPSG:32643',Affine(30,0,776640,0,-30,1433340),width,height)


def test_complete_blocks_geometry_and_partition(tmp_path):
    grid=fixture_grid()
    mask=np.ones(grid.shape,dtype=bool)
    features=cells(grid,mask)
    assert len(features)==4
    assert [f['properties']['eligible_pixel_count'] for f in features]==[100]*4
    assert all(shape(f['geometry']).area==90000 for f in features)
    assert shape(features[0]['geometry']).bounds==(776640,1433040,776940,1433340)
    path=tmp_path/'synthetic.gpkg'
    write_cells(path,grid,features)
    _,result=validate(path,grid,mask)
    assert result['partition_exact'] and result['overlap_area_m2']==0
    assert result['max_vertex_alignment_error_source_pixels']==0


def test_ids_shuffle_regeneration_years_and_pilot():
    grid=fixture_grid(40,40)
    mask=np.ones(grid.shape,dtype=bool)
    first=cells(grid,mask)
    shuffled=list(first); random.Random(7).shuffle(shuffled)
    as_dict=lambda fs:{f['properties']['cell_id']:f for f in fs}
    assert as_dict(first)==as_dict(shuffled)==as_dict(cells(grid,mask))
    window=dict(row=10,col=20,height=20,width=10)
    assert [f['properties']['cell_id'] for f in select_window(grid,first,**window)]==['r001_c002','r002_c002']
    assert as_dict(select_window(grid,first,**window))==as_dict(select_window(grid,shuffled,**window))
    for year in (2005,2010,2015,2020,2025):
        assert pixel_to_cell(grid,[10,29],[20,29]).tolist()==['r001_c002','r002_c002']
    # A non-cell-aligned pilot still selects the unchanged global square.
    selected=select_window(grid,first,row=11,col=21,height=1,width=1)
    assert selected==[first[6]] and selected[0]['properties']['eligible_pixel_count']==100


@pytest.mark.parametrize('change',[{'transform':Affine(30,0,776655,0,-30,1433340)},
                                 {'transform':Affine(30,1,776640,0,-30,1433340)},
                                 {'crs':'EPSG:32644'}, {'width':19}])
def test_reject_shift_crs_shear_and_dimension_mismatch(change):
    grid=fixture_grid()
    profile=dict(driver='GTiff',width=20,height=20,count=1,dtype='float32',crs=grid.crs,transform=grid.affine)
    profile.update(change)
    with MemoryFile() as memory, memory.open(**profile) as source:
        with pytest.raises(ValueError): check_alignment(source,grid)


def test_partial_edges_no_padded_pixels_and_zero_cells_excluded():
    grid=fixture_grid(15,23)
    mask=np.ones(grid.shape,dtype=bool); mask[:10,:10]=False
    features=cells(grid,mask)
    assert len(features)==5
    assert sum(f['properties']['eligible_pixel_count'] for f in features)==245
    last=features[-1]['properties']
    assert (last['source_row_start'],last['source_row_stop'],last['source_col_start'],last['source_col_stop'])==(20,23,10,15)
    assert last['eligible_pixel_count']==15 and last['eligible_area_km2']==pytest.approx(.0135)
    assert shape(features[-1]['geometry']).area==90000
    assert cells(grid,np.zeros(grid.shape,dtype=bool))==[]
    assert coverage(grid,np.zeros(grid.shape,dtype=bool),mask)==[]


def test_boundary_denominator_exact_half_and_below():
    grid=fixture_grid(20,10)
    eligible=np.zeros(grid.shape,dtype=bool); eligible[:4,:]=True
    valid=np.zeros(grid.shape,dtype=bool); valid[:2,:10]=True; valid[:2,10:]=True; valid[0,10]=False
    output=coverage(grid,eligible,valid)
    assert output[0]==dict(cell_id='r000_c000',eligible_pixel_count=40,valid_pixel_count=20,valid_fraction=.5,retained=True)
    assert output[1]['valid_pixel_count']==19 and output[1]['valid_fraction']==19/40 and not output[1]['retained']
    # Pixels outside the AOI never improve validity.
    valid[~eligible]=True
    assert coverage(grid,eligible,valid)==output


def test_nodata_nonfinite_masks_and_independent_thermal():
    values=np.ones((2,10,10),dtype='float32')
    values[0,0,0]=-9999; values[0,0,1]=np.nan
    masks=np.ones(values.shape,dtype='uint8')*255; masks[0,0,2]=0
    assert valid_pixels(values,masks=masks).sum()==97
    optical=valid_pixels(values[1],masks=masks[1])
    assert optical.sum()==100
    masked=np.ma.array(values,mask=False); masked.mask[1,0,3]=True
    assert valid_pixels(masked,masks=masks).sum()==96


def test_named_raster_masks_honoured_in_addition_to_nodata():
    grid=fixture_grid(10,10)
    with MemoryFile() as memory, memory.open(driver='GTiff',width=10,height=10,count=2,
            dtype='float32',crs=grid.crs,transform=grid.affine,nodata=-9999) as source:
        data=np.ones((2,10,10),dtype='float32'); data[0,0,0]=-9999
        source.write(data); source.set_band_description(1,'lst_c'); source.set_band_description(2,'ndvi')
        mask=np.ones((10,10),dtype='uint8')*255; mask[0,1]=0; source.write_mask(mask)
        assert raster_validity(source,grid,['lst_c']).sum()==98
        assert raster_validity(source,grid,['ndvi']).sum()==99
        assert raster_validity(source,grid,['lst_c','ndvi']).sum()==98


def test_pixel_domain_and_coverage_shapes():
    grid=fixture_grid()
    for rows,cols in [([-1],[0]),([20],[0]),([0],[20]),([1.5],[0])]:
        with pytest.raises(ValueError): pixel_to_cell(grid,rows,cols)
    with pytest.raises(ValueError): coverage(grid,np.ones((10,10),dtype=bool),np.ones((10,10),dtype=bool))
    with pytest.raises(ValueError): select_window(grid,[],row=0,col=0,height=21,width=1)


def test_inverse_projected_centres_for_aoi_with_hole():
    from pyproj import Transformer
    grid=fixture_grid(10,10)
    xs,ys=np.meshgrid(np.arange(10)*30+776655,1433325-np.arange(10)*30)
    lon,lat=Transformer.from_crs(grid.crs,4326,always_xy=True).transform(xs,ys)
    outer=box(lon.min()-.01,lat.min()-.01,lon.max()+.01,lat.max()+.01)
    hole=box(lon[4,4]-1e-6,lat[4,4]-1e-6,lon[4,4]+1e-6,lat[4,4]+1e-6)
    polygon=Polygon(outer.exterior.coords,[hole.exterior.coords])
    mask=eligible_pixels(grid,polygon)
    assert mask.sum()==99 and not mask[4,4]


def test_transition_toy_fixture_only():
    old=np.array([1,2,3,4]); new=np.array([1,1,3,4])
    assert int(((old==2)&(new==1)).sum())==1
    assert int((old==new).sum())==3


def test_manifest_ready_is_not_proof_and_resolver_rejects_changed_bytes(tmp_path):
    import csv
    from analysis.change.audit import VERIFIED, records, resolve_verified
    from analysis.change.grid import fingerprint
    manifests=tmp_path/'manifests'; manifests.mkdir()
    data=tmp_path/'data'; data.mkdir()
    product=data/'fixture.tif'; product.write_bytes(b'SYNTHETIC product bytes')
    row=dict(product='env',year='2020',scope='final',version='SYNTHETIC',grid_id='SYNTHETIC',
             crs='EPSG:32643',band_order='lst_c,ndvi,ndbi,ndwi',units='degC,unitless,unitless,unitless',
             nodata='-9999',valid_fraction='1',asset_uri='',file_uri='',relative_path='fixture.tif',commit='',status='ready')
    manifest=manifests/'navya.csv'
    with manifest.open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(row)); writer.writeheader(); writer.writerow(row)
    audit_path=tmp_path/'synthetic_audit.json'
    audit_path.write_text(json.dumps(dict(inputs=[])))
    key=dict(owner='navya',product='env',year=2020,scope='final',version='SYNTHETIC')
    with pytest.raises(ValueError,match='verified local'): resolve_verified(tmp_path,data,audit_path,**key)
    # An audit binds a specific manifest and specific bytes, not a status word.
    audit_path.write_text(json.dumps(dict(inputs=[dict(owner='navya',declared=row,category=VERIFIED,
        manifest_sha256=fingerprint(manifest),local=dict(sha256=fingerprint(product)))])))
    assert resolve_verified(tmp_path,data,audit_path,**key)==product
    product.write_bytes(b'SYNTHETIC changed bytes')
    with pytest.raises(ValueError,match='changed'): resolve_verified(tmp_path,data,audit_path,**key)
    with manifest.open('a') as stream: stream.write('\n')
    with pytest.raises(ValueError,match='verified local'): resolve_verified(tmp_path,data,audit_path,**key)


def test_manifest_paths_cannot_escape_data_dir():
    from analysis.change.audit import local_candidates
    with pytest.raises(ValueError): local_candidates(dict(relative_path='../escape.tif',file_uri=''),'/tmp')
