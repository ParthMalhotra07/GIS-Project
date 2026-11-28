"""Independent persisted hotspot, raw-pixel and persistence checks."""
import json
import math
from pathlib import Path

import fiona
import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.windows import Window
from scipy.stats import false_discovery_control
from shapely.geometry import shape

from .grid import ROOT, fingerprint, load_contract, select_window
from .lulc_inputs import YEARS
from .transitions import read_csv


def annual_rows(path):
    rows=read_csv(path)
    integers={'year','eligible_pixel_count','valid_pixel_count','exceedance_count'}
    booleans={'coverage_eligible','test_valid','hot'}
    floats={'valid_fraction','mean_c','mean_k','g_observed','z','p_upper','q_bh'}
    for r in rows:
        for key in integers|booleans|floats:
            if r[key]=='': r[key]=None
            elif key in integers: r[key]=int(r[key])
            elif key in booleans:
                if r[key] not in ('True','False'): raise ValueError('Invalid nullable boolean')
                r[key]=r[key]=='True'
            else: r[key]=float(r[key])
    return rows


def raw_cell_check(root,run,row,feature):
    grid,aoi,_=load_contract(root)
    p=feature['properties']; r=p['source_row_start']; c=p['source_col_start']
    h=p['source_row_stop']-r; w=p['source_col_stop']-c
    reference=run['input_references'][str(row['year'])]
    with rasterio.open(reference['path']) as src:
        index=src.descriptions.index('lst_c')+1
        vals=src.read(index,window=Window(c,r,w,h))
        masks=src.read_masks(index,window=Window(c,r,w,h))>0
    rr,cc=np.meshgrid(np.arange(r,r+h),np.arange(c,c+w),indexing='ij')
    lon,lat=Transformer.from_crs(grid.crs,4326,always_xy=True).transform(grid.affine.c+(cc+.5)*30,grid.affine.f-(rr+.5)*30)
    west,south,east,north=aoi.bounds
    eligible=(lon>=west)&(lon<=east)&(lat>=south)&(lat<=north)
    valid=eligible&masks&(vals!=-9999)&np.isfinite(vals)
    mean=float(np.mean(vals[valid],dtype='float64')) if valid.any() else None
    if int(eligible.sum())!=row['eligible_pixel_count'] or int(valid.sum())!=row['valid_pixel_count']:
        raise ValueError('Independent raw-cell eligible/valid count mismatch')
    if mean is not None and not math.isclose(mean,row['mean_c'],rel_tol=0,abs_tol=1e-10):
        raise ValueError('Independent Celsius mean mismatch')
    if row['mean_k'] is not None and not math.isclose(mean+273.15,row['mean_k'],rel_tol=0,abs_tol=1e-10):
        raise ValueError('Independent Kelvin mean mismatch')
    return dict(year=row['year'],cell_id=row['cell_id'],source_row=r,source_col=c,
                eligible_pixel_count=int(eligible.sum()),valid_pixel_count=int(valid.sum()),
                mean_c=mean,mean_k=row['mean_k'],valid_fraction=row['valid_fraction'],passed=True)


def validate_run(directory,grid=None,features=None):
    directory=Path(directory)
    run=json.loads((directory/'run.json').read_text())
    for path,sha in run['output_sha256'].items():
        if fingerprint(directory/path)!=sha: raise ValueError(f'Output hash mismatch: {path}')
    for ref in run['input_references'].values():
        if fingerprint(ref['path'])!=ref['sha256']: raise ValueError('Temperature source changed')
    if grid is None:
        grid,_,config=load_contract()
        with fiona.open(ROOT/'analysis/change/cells.gpkg',layer='cells') as source:
            features=[dict(properties=dict(f['properties']),geometry=dict(f['geometry'])) for f in source]
        if run['mode']=='pilot':
            p=config['pilot_grid']; features=select_window(grid,features,row=p['row_offset'],col=p['col_offset'],height=p['height'],width=p['width'])
    by_id={f['properties']['cell_id']:f for f in features}
    rows=annual_rows(directory/'annual_cells.csv')
    keys={(r['year'],r['cell_id']) for r in rows}
    if len(keys)!=len(rows) or keys!={(y,i) for y in run['years'] for i in by_id}:
        raise ValueError('Annual cell/year keys missing or duplicated')
    lookup={(r['year'],r['cell_id']):r for r in rows}
    with fiona.open(directory/'hotspot_cells.gpkg',layer='hotspot_cells') as source:
        if source.crs.to_epsg()!=32643 or len(source)!=len(rows): raise ValueError('Hotspot GPKG CRS/count mismatch')
        for feature in source:
            props=dict(feature['properties']); r=lookup[props['year'],props['cell_id']]
            if not shape(feature['geometry']).equals_exact(shape(by_id[r['cell_id']]['geometry']),0): raise ValueError('Canonical geometry changed')
            for k,value in r.items():
                actual=props[k]
                if isinstance(value,float):
                    if actual is None or not math.isclose(actual,value,rel_tol=0,abs_tol=1e-12): raise ValueError(f'GPKG float mismatch {k}')
                elif actual!=value: raise ValueError(f'GPKG nullable/status mismatch {k}')
    summaries={int(r['year']):r for r in read_csv(directory/'annual_summary.csv')}
    evidence=[]; raw_checks=[]
    for year in run['years']:
        annual=[r for r in rows if r['year']==year]
        for r in annual:
            p=by_id[r['cell_id']]['properties']; denominator=p['eligible_pixel_count']
            if r['eligible_pixel_count']!=denominator or not 0<=r['valid_pixel_count']<=denominator:
                raise ValueError('Annual pixel counts changed')
            if r['valid_fraction']!=r['valid_pixel_count']/denominator or r['coverage_eligible']!=(2*r['valid_pixel_count']>=denominator):
                raise ValueError('Coverage threshold/denominator mismatch')
            if r['test_valid']:
                if not r['coverage_eligible'] or r['hot'] is None: raise ValueError('Tested result missing eligibility/flag')
            elif any(r[k] is not None for k in ('z','p_upper','q_bh','hot')):
                raise ValueError('Untested cell has inferential values or false flag')
        tested=sorted([r for r in annual if r['test_valid']],key=lambda r:r['cell_id'])
        summary=summaries[year]
        expected=dict(cells=len(annual),coverage_eligible=sum(r['coverage_eligible'] for r in annual),
                      tested=len(tested),hot=sum(r['hot'] is True for r in annual),
                      tested_nonhot=sum(r['hot'] is False for r in annual),hot_undefined=sum(r['hot'] is None for r in annual))
        for k,value in expected.items():
            if int(summary[k])!=value: raise ValueError('Annual summary mismatch')
        weights=json.loads((directory/'weights'/f'{year}.json').read_text())
        ids=weights['ordered_ids']
        if ids!=sorted(ids) or len(ids)!=len(set(ids)): raise ValueError('Weights ordering mismatch')
        if tested:
            q=false_discovery_control([r['p_upper'] for r in tested],method='bh')
            for r,adjusted in zip(tested,q):
                if not math.isclose(r['q_bh'],adjusted,rel_tol=0,abs_tol=1e-12): raise ValueError('Independent scipy BH mismatch')
                if r['p_upper']!=(1+r['exceedance_count'])/(run['significance']['B']+1): raise ValueError('Upper-tail count formula mismatch')
                if r['hot']!=(r['z']>0 and r['q_bh']<=.05): raise ValueError('Hotspot sign/threshold mismatch')
            positions={(by_id[i]['properties']['cell_row'],by_id[i]['properties']['cell_col']):i for i in ids}
            for i in ids:
                p=by_id[i]['properties']
                neighbours=sorted(positions[(p['cell_row']+dr,p['cell_col']+dc)] for dr in (-1,0,1) for dc in (-1,0,1)
                                  if (dr or dc) and (p['cell_row']+dr,p['cell_col']+dc) in positions)
                if neighbours!=weights['neighbours'][i] or i in neighbours: raise ValueError('Independent global-lattice Queen mismatch')
            sample=json.loads((directory/'samples'/f'{year}.json').read_text())
            r=lookup[year,sample['cell_id']]
            simulations=np.array(sample['simulation_values'])
            if len(simulations)!=run['significance']['B']: raise ValueError('Sample simulation length mismatch')
            count=int(np.count_nonzero(simulations>=sample['g_observed']))
            if count!=r['exceedance_count'] or (1+count)/(len(simulations)+1)!=r['p_upper']:
                raise ValueError('Independent actual-simulation upper-tail mismatch')
            with_self=[*weights['neighbours'][r['cell_id']],r['cell_id']]
            if with_self.count(r['cell_id'])!=1 or sorted(with_self)!=sample['weights_with_self']:
                raise ValueError('Independent self-inclusion mismatch')
            y=np.array([lookup[year,i]['mean_k'] for i in ids])
            local_sum=sum(lookup[year,i]['mean_k'] for i in with_self)
            cardinality=len(with_self)
            manual_z=(local_sum-cardinality*y.mean())/np.sqrt(np.var(y)*(len(y)*cardinality-cardinality**2)/(len(y)-1))
            if not math.isclose(local_sum/y.sum(),r['g_observed'],rel_tol=0,abs_tol=1e-14) or not math.isclose(manual_z,r['z'],rel_tol=0,abs_tol=1e-6):
                raise ValueError('Independent sample observed Gi*/analytical Z mismatch')
            evidence.append(dict(year=year,cell_id=r['cell_id'],neighbours=weights['neighbours'][r['cell_id']],
                                 self_included_exactly_once=True,p_upper=r['p_upper'],q_bh=r['q_bh'],z=r['z'],
                                 inclusive_exceedances=count,B=len(simulations),independent_scipy_bh=True))
            raw_checks.append(raw_cell_check(ROOT,run,r,by_id[r['cell_id']]))
        boundary=next((r for r in annual if r['eligible_pixel_count']<100),None)
        if boundary: raw_checks.append(raw_cell_check(ROOT,run,boundary,by_id[boundary['cell_id']]))
    persistence=read_csv(directory/'persistence.csv')
    if len(persistence)!=len(by_id) or {r['cell_id'] for r in persistence}!=set(by_id): raise ValueError('Persistence keys mismatch')
    expected_persistent={}
    for r in persistence:
        annual=[lookup.get((year,r['cell_id'])) for year in YEARS]
        eligible=sum(a is not None and a['coverage_eligible'] for a in annual)
        tested=sum(a is not None and a['test_valid'] for a in annual)
        hot=sum(a is not None and a['test_valid'] and a['hot'] is True for a in annual)
        definitive=hot>=3 if eligible==5 and tested==5 else None
        actual=None if r['persistent']=='' else r['persistent']=='True'
        if (int(r['eligible_years']),int(r['tested_years']),int(r['hot_years']),actual)!=(eligible,tested,hot,definitive):
            raise ValueError('Independent five-annual-row persistence mismatch')
        expected_persistent[r['cell_id']]=(definitive,eligible,tested,hot)
    with fiona.open(directory/'persistence.gpkg',layer='persistence') as source:
        if len(source)!=len(by_id) or source.crs.to_epsg()!=32643: raise ValueError('Persistence GPKG count/CRS mismatch')
        for feature in source:
            p=feature['properties']; expected=expected_persistent[p['cell_id']]
            if (p['persistent'],p['eligible_years'],p['tested_years'],p['hot_years'])!=expected: raise ValueError('Persistence GPKG values mismatch')
            if not shape(feature['geometry']).equals_exact(shape(by_id[p['cell_id']]['geometry']),0): raise ValueError('Persistence geometry changed')
    counts=dict(defined=sum(v[0] is not None for v in expected_persistent.values()),persistent=sum(v[0] is True for v in expected_persistent.values()),
                nonpersistent=sum(v[0] is False for v in expected_persistent.values()),undefined=sum(v[0] is None for v in expected_persistent.values()))
    if counts!=run['persistence_counts']: raise ValueError('Persistence summary mismatch')
    return dict(passed=True,reopened=True,annual_keys=len(rows),canonical_geometry_verified=True,
                null_inference_flags_preserved=True,annual_summary_counts_verified=True,
                independent_raw_temperature_checks=raw_checks,independent_p_and_bh_checks=evidence,
                persistence_counts=counts,all_persistence_records_checked_against_five_years=True)
