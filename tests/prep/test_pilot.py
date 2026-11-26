"""All imagery in this module is SYNTHETIC, not delivery evidence."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
import rasterio
from affine import Affine
from pyproj import Transformer
from gee.prep import pilot
from tests.prep.fake_ee import Image, Collection, EE


def observation(qa=0, sat=0, temp=45000, missing=None):
    v={b:10000 for b in pilot.SR}
    v.update(ST_B10=temp,QA_PIXEL=qa,QA_RADSAT=sat)
    return Image(v,{k:k!=missing for k in v})


def test_known_dn_band_mapping_units():
    v=pilot.scale_observation(pilot.mask_observation(observation(),EE),EE)
    assert list(v.v)==pilot.BANDS
    assert list(v.v.values())==pytest.approx([0.075]*6+[302.8109])
    assert pilot.UNITS==['reflectance']*6+['kelvin']


@pytest.mark.parametrize('bit',range(6))
def test_excluded_qa_bits(bit):
    assert not any(pilot.mask_observation(observation(qa=1<<bit),EE).m.values())


def test_water_valid_and_radsat_excluded():
    assert all(pilot.mask_observation(observation(qa=128),EE).m.values())
    assert not any(pilot.mask_observation(observation(sat=2),EE).m.values())


def test_thermal_gap_does_not_erase_optical():
    v=pilot.mask_observation(observation(temp=0),EE)
    assert all(v.m[b] for b in pilot.SR)
    assert not v.m['ST_B10']
    v=pilot.mask_observation(observation(missing='SR_B4'),EE)
    assert not any(v.m[b] for b in pilot.SR)
    assert v.m['ST_B10']


def test_counts_and_medians_are_independent():
    source=Collection([observation(qa=128),observation(temp=0),observation(qa=8),
                       observation(missing='SR_B4')])
    images=pilot.composite(EE,source,None)
    assert images['qa'].v=={'n_opt':2,'n_temp':2}
    assert images['stack'].v['lst_k']==pytest.approx(302.8109)
    gap=pilot.composite(EE,Collection([observation(temp=0)]),None)
    assert gap['qa'].v=={'n_opt':1,'n_temp':0}
    assert gap['stack'].m['blue'] and not gap['stack'].m['lst_k']


def test_empty_and_overflow_fail():
    for count in [0,65536]:
        with pytest.raises(ValueError): pilot.assert_nonempty(count)


def test_grid_aoi_window_and_300m_alignment():
    g,a=pilot.contract();p=g['pilot_grid'];t=g['transform'];pt=p['transform']
    assert pt==[30,0,t[2]+p['col_offset']*30,0,-30,t[5]-p['row_offset']*30]
    assert p['col_offset']+p['width']<=g['width']
    assert p['row_offset']+p['height']<=g['height']
    assert all(p[k]%10==0 for k in ['col_offset','row_offset','width','height'])
    assert p['bounds']==[pt[2],pt[5]-30*p['height'],pt[2]+30*p['width'],pt[5]]
    coords=a['features'][0]['geometry']['coordinates'][0]
    tr=Transformer.from_crs(4326,g['crs'],always_xy=True)
    for x,y in coords:
        e,n=tr.transform(x,y)
        assert g['bounds'][0]<=e<=g['bounds'][2] and g['bounds'][1]<=n<=g['bounds'][3]
    assert g['season']['end_exclusive']=='2020-04-01'
    assert pilot.eligible_pixels(g,a).sum()==p['width']*p['height']


def write_pair(path):
    g,a=pilot.contract();p=g['pilot_grid'];h,w=p['height'],p['width']
    stack=np.full((7,h,w),0.075,dtype='float32');stack[6]=302.8109
    qa=np.full((2,h,w),2,dtype='uint16')
    stack[6,2,3]=-9999;qa[1,2,3]=0
    stack[:,3,4]=-9999;qa[:,3,4]=0
    for product,data,names,nodata in [('stack',stack,pilot.BANDS,-9999),('qa',qa,['n_opt','n_temp'],None)]:
        with rasterio.open(path/f'{product}_2020.tif','w',driver='GTiff',width=w,height=h,
             count=len(data),dtype=data.dtype,crs=g['crs'],transform=Affine(*p['transform']),nodata=nodata) as ds:
            ds.write(data)
            for i,name in enumerate(names,1):ds.set_band_description(i,name)
            for i,unit in enumerate(pilot.UNITS if product=='stack' else ['observations']*2,1):
                ds.update_tags(i,units=unit)


def test_reopen_synthetic_raster_and_thermal_mask(tmp_path):
    write_pair(tmp_path)
    v=pilot.validate_pair(tmp_path,2)
    assert v['coverage'][0]['valid_pixels']==199999
    assert v['coverage'][6]['valid_pixels']==199998
    assert v['aggregate_valid_fraction']==199998/200000


def test_wrong_affine_rejected(tmp_path):
    write_pair(tmp_path)
    with rasterio.open(tmp_path/'qa_2020.tif','r+') as ds:
        ds.transform=Affine(30,0,785655,0,-30,1430340)
    with pytest.raises(AssertionError,match='transform'):pilot.validate_pair(tmp_path,2)


def test_corrupt_qa_rejected(tmp_path):
    write_pair(tmp_path)
    with rasterio.open(tmp_path/'qa_2020.tif','r+') as ds:
        q=ds.read();q[1,2,3]=1;ds.write(q)
    with pytest.raises(AssertionError,match='QA/mask'):pilot.validate_pair(tmp_path,2)


def test_js_mask_scale_matches_python():
    script=Path(__file__).with_name('test_build_stack.cjs')
    subprocess.run(['node',str(script)],check=True,cwd=pilot.ROOT)


def test_optical_fill_rejected_before_scaling():
    raw=observation();raw.v['SR_B3']=0
    masked=pilot.mask_observation(raw,EE)
    assert not any(masked.m[b] for b in pilot.SR)
    assert masked.m['ST_B10']
    raw=observation();raw.v.update({b:10000+i*1000 for i,b in enumerate(pilot.SR)})
    scaled=pilot.scale_observation(pilot.mask_observation(raw,EE),EE)
    assert [scaled.v[b] for b in pilot.OPT]==pytest.approx([0.075+i*0.0275 for i in range(6)])


def test_ee_api_graph_and_export_configuration_offline():
    # Official client registry, mocked transport: no real EE evaluation claimed.
    import ee
    from ee import apitestcase
    case=apitestcase.ApiTestCase()
    case.setUp()
    try:
        grid,aoi=pilot.contract();w=grid['pilot_grid']
        geom=ee.Geometry(aoi['features'][0]['geometry'],None,False)
        source=pilot.select_collection(ee,geom,grid)
        graph=json.loads(source.serialize())
        serialized=json.dumps(graph)
        assert 'L2SP' in serialized and '2020-04-01' in serialized
        metadata_graph=pilot.source_metadata(ee,source,6).serialize()
        assert 'Element.toDictionary' in metadata_graph
        assert 'LANDSAT_PRODUCT_ID' in metadata_graph
        images=pilot.composite(ee,source,geom)
        for product in ['stack','qa']:
            graph=images[product].serialize()
            assert ('reduce.median' if product == 'stack' else 'reduce.count') in graph
            task=ee.batch.Export.image.toAsset(image=images[product],
                description='synthetic_graph_only',assetId='projects/test-project/assets/pilot/v1/'+product,
                crs=grid['crs'],crsTransform=w['transform'],
                region=pilot.export_region(ee,grid),
                pyramidingPolicy={'.default':'sample'},maxPixels=10_000_000)
            exported=json.loads(task.config['expression'].serialize())
            def invocations(value):
                if isinstance(value,dict):
                    if 'functionInvocationValue' in value: yield value['functionInvocationValue']
                    for child in value.values(): yield from invocations(child)
                elif isinstance(value,list):
                    for child in value: yield from invocations(child)
            reprojections=[x for x in invocations(exported) if x['functionName']=='Image.reproject']
            assert len(reprojections)==1
            args=reprojections[0]['arguments']
            assert args['crsTransform']['constantValue']==w['transform']
            projection=exported['values'][args['crs']['valueReference']]
            assert projection['functionInvocationValue']['arguments']['crs']['constantValue']=='EPSG:32643'
            assert 'scale' not in args
            rectangles=[x for x in invocations(exported) if x['functionName']=='GeometryConstructors.Rectangle']
            assert rectangles[0]['arguments']['coordinates']['constantValue']==[785641,1415341,797639,1430339]
    finally:
        case.tearDown()


def test_virtual_root_preflight_does_not_invent_shared_access(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(pilot,'RESULTS',tmp_path)
    def forbidden(*_):
        raise AssertionError('Virtual root is not an ACL-bearing asset')
    fake=SimpleNamespace(Initialize=lambda **_:None,
        batch=SimpleNamespace(Task=SimpleNamespace(list=lambda:[])),
        data=SimpleNamespace(getAssetRoots=lambda:[],listAssets=lambda _:dict(assets=[]),
                             getAssetAcl=forbidden))
    result=pilot.preflight(fake,'test-project','projects/test-project/assets',None)
    assert result['status']=='accessible'
    assert result['shared_access_verified'] is False
    assert 'consumer access' in result['access_limitation']


def test_validated_pending_manifest_preserves_existing_final_rows(tmp_path, monkeypatch):
    import csv
    g,a=pilot.contract()
    (tmp_path/'config').mkdir();(tmp_path/'manifests').mkdir()
    (tmp_path/'config/grid.json').write_text(json.dumps(g))
    (tmp_path/'config/aoi.geojson').write_text(json.dumps(a))
    with (pilot.ROOT/'manifests/dayal.csv').open() as f:
        original=list(csv.DictReader(f))
    fields=list(original[0])
    final_rows=[r for r in original if r['scope']=='final']
    pilot.table(tmp_path/'manifests/dayal.csv',fields,original)
    monkeypatch.setattr(pilot,'ROOT',tmp_path)
    run=dict(version='v1',producing_commit='synthetic-test-commit',
             asset_ids={'stack':'projects/test-project/assets/pilot/v1/stack_2020',
                        'qa':'projects/test-project/assets/pilot/v1/qa_2020'})
    validation=dict(aggregate_valid_fraction=0.9,directory=str(tmp_path.resolve()))
    pilot.write_delivery_manifest(run,validation,'consumer_access_pending')
    with (tmp_path/'manifests/dayal.csv').open() as f: rows=list(csv.DictReader(f))
    assert [r for r in rows if r['scope']=='final']==final_rows
    pilots=[r for r in rows if r['scope']=='pilot' and r['version']=='v1']
    assert len(pilots)==2
    assert all(r['status']=='consumer_access_pending' for r in pilots)
    assert all(r['commit']=='synthetic-test-commit' for r in pilots)


def test_export_edge_inset_preserves_all_target_pixel_centers():
    from rasterio.features import geometry_mask
    g,_=pilot.contract();p=g['pilot_grid'];w,s,e,n=p['bounds']
    inset={'type':'Polygon','coordinates':[[[w+1,s+1],[e-1,s+1],[e-1,n-1],[w+1,n-1],[w+1,s+1]]]}
    eligible=geometry_mask([inset],(p['height'],p['width']),Affine(*p['transform']),invert=True)
    assert eligible.all() and eligible.sum()==200000


def test_fractional_positive_mask_is_valid_but_zero_is_missing():
    stack=Image(dict.fromkeys(pilot.BANDS,0.075),dict.fromkeys(pilot.BANDS,0.9647058844566345))
    qa=Image({'n_opt':6,'n_temp':6})
    difference=pilot.qa_validity_difference(stack,qa)
    assert not any(difference.v.values())
    stack.m['lst_k']=0
    difference=pilot.qa_validity_difference(stack,qa)
    assert difference.v['lst_k'] and not difference.v['blue']
