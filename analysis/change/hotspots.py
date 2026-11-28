"""Annual binary-Queen Gi* and five-year persistence; Dayal's Pulkit takeover."""
import os
for _thread_var in ('NUMBA_NUM_THREADS','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[_thread_var]='1'

import argparse
from collections import Counter
from datetime import datetime, timezone
import gc
import importlib.metadata
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import esda
from esda import G_Local
from libpysal.weights import Queen, W
import numba
import numpy as np
from shapely.geometry import shape
from threadpoolctl import threadpool_limits

from .grid import ROOT, check_alignment, eligible_pixels, fingerprint, load_contract, select_window
from .validity import YEARS
from .transitions import write_csv,code_provenance

numba.set_num_threads(1)
ALPHA=.05
MIN_CELLS=4
SIMULATION_LIMIT_BYTES=512*1024**2


def celsius_to_kelvin(value):
    if value is None or not np.isfinite(value) or value==-9999:
        return None
    return float(value)+273.15


def aggregate_year(year,path,grid,features,eligible):
    """Only LST validity enters coverage; optical/joint masks are not used."""
    import rasterio
    with rasterio.open(path) as source:
        check_alignment(source,grid)
        if source.descriptions.count('lst_c')!=1: raise ValueError('Unambiguous named lst_c required')
        band=source.descriptions.index('lst_c')+1
        values=source.read(band)
        valid=(source.read_masks(band)>0)&(values!=-9999)&np.isfinite(values)
    return aggregate_array(year, values, valid, features, eligible)


def aggregate_array(year, values, valid, features, eligible):
    """Reuse historical 50% LST threshold with an explicit input validity mask."""
    if values.shape != eligible.shape or valid.shape != eligible.shape or valid.dtype != bool:
        raise ValueError('Hotspot arrays must match the eligible source grid')
    rows=[]
    for feature in sorted(features,key=lambda f:f['properties']['cell_id']):
        p=feature['properties']
        ys=slice(p['source_row_start'],p['source_row_stop']); xs=slice(p['source_col_start'],p['source_col_stop'])
        local_eligible=eligible[ys,xs]; denominator=int(local_eligible.sum())
        if denominator!=p['eligible_pixel_count']: raise ValueError('Phase 1 eligible denominator changed')
        selection=local_eligible&valid[ys,xs]; count=int(selection.sum())
        mean=float(values[ys,xs][selection].mean(dtype='float64')) if count else None
        retained=denominator>0 and 2*count>=denominator
        reason='' if retained else 'no_eligible_pixels' if not denominator else 'no_valid_lst' if not count else 'below_50_percent_lst'
        rows.append(dict(year=int(year),cell_id=p['cell_id'],eligible_pixel_count=denominator,
                         valid_pixel_count=count,valid_fraction=count/denominator if denominator else None,
                         mean_c=mean,mean_k=celsius_to_kelvin(mean) if retained else None,
                         coverage_eligible=bool(retained),eligibility_status='eligible' if retained else 'excluded',
                         coverage_reason=reason,test_valid=False,inference_status='not_tested',inference_reason=reason,
                         g_observed=None,z=None,p_upper=None,q_bh=None,hot=None,exceedance_count=None))
    return rows


def bh_adjust(p_values):
    p=np.asarray(p_values,dtype='float64')
    if p.ndim!=1 or not np.all(np.isfinite(p)) or np.any((p<0)|(p>1)):
        raise ValueError('Finite p-values in [0,1] required')
    if not p.size: return np.empty(0)
    order=np.argsort(p,kind='stable')
    ranked=p[order]*len(p)/np.arange(1,len(p)+1)
    corrected=np.minimum.accumulate(ranked[::-1])[::-1].clip(0,1)
    output=np.empty_like(corrected); output[order]=corrected
    return output


def upper_tail(observed,simulations):
    observed=np.asarray(observed,dtype='float64'); sims=np.asarray(simulations)
    if observed.ndim!=1 or sims.ndim!=2 or sims.shape[1]!=len(observed) or sims.shape[0]<1:
        raise ValueError('Expected observed (n,), simulations (B,n)')
    if not np.all(np.isfinite(observed)) or not np.all(np.isfinite(sims)):
        raise ValueError('Nonfinite observed or simulated statistics')
    counts=np.empty(len(observed),dtype='int64')
    for start in range(0,len(observed),128):
        counts[start:start+128]=np.count_nonzero(sims[:,start:start+128]>=observed[None,start:start+128],axis=0)
    return (1+counts)/(sims.shape[0]+1),counts


def hotspot_flag(z,q):
    return None if z is None or q is None or not np.isfinite(z) or not np.isfinite(q) else bool(z>0 and q<=ALPHA)


def queen_weights(ids,geometries):
    if ids!=sorted(ids) or len(ids)!=len(set(ids)): raise ValueError('Unique sorted IDs required')
    q=Queen.from_iterable([geometries[i] for i in ids],ids=ids,silence_warnings=True)
    # Queen's set-derived neighbour iteration must not affect simulation order.
    w=W({i:sorted(q.neighbors[i]) for i in ids},id_order=ids,silence_warnings=True)
    w.transform='B'
    if list(w.id_order)!=ids or np.any(w.sparse.diagonal()!=0) or not np.all(w.sparse.data==1):
        raise ValueError('Invalid pre-Gi* binary Queen graph')
    if w.asymmetries: raise ValueError('Asymmetric Queen adjacency')
    return w


def infer_year(rows,features,*,permutations=999,seed=42):
    """Test valid annual cells; undefined or excluded flags remain NULL."""
    if not isinstance(permutations,int) or permutations<1: raise ValueError('Positive integer B required')
    started=time.monotonic()
    result=[dict(r) for r in sorted(rows,key=lambda r:r['cell_id'])]
    if len({r['cell_id'] for r in result})!=len(result): raise ValueError('Duplicate annual cell IDs')
    by_id={r['cell_id']:r for r in result}
    geometries={f['properties']['cell_id']:shape(f['geometry']) for f in features}
    candidates=[]
    for row in result:
        if row['coverage_eligible']:
            if row['mean_k'] is None or not np.isfinite(row['mean_k']) or row['mean_k']<=0:
                row['inference_reason']='nonfinite_or_nonpositive_kelvin'
            else: candidates.append(row['cell_id'])
    audit=dict(seed=seed,B=permutations,n_jobs=1,transform='B',star=True,
               original_eligible_ids=list(candidates),island_ids=[],ordered_ids=[],components=0,
               z_definition='esda.G_Local.Zs: analytical normal-moment standardization of binary Gi* Gs',
               permutation_scheme='esda conditional randomization: focal temperature held fixed; other eligible, non-island cells sampled without replacement',
               p_definition='(1 + number of actual simulated Gi* >= observed Gs)/(B+1)',
               simulation_orientation='sim[B,n], rGs[n,B]; verified from installed esda source and runtime',
               bh_family='finite tested statistics separately within this year; not across years/components',
               disconnected_policy='Components are logged; one annual permutation population and BH family, not separate component tests')
    if not candidates:
        audit['status']='no_eligible_cells'; return result,audit,None
    initial=queen_weights(candidates,geometries)
    islands=sorted(initial.islands); audit['island_ids']=islands
    for i in islands: by_id[i]['inference_reason']='island_no_queen_neighbours'
    ids=[i for i in candidates if i not in set(islands)]
    audit['ordered_ids']=ids
    if len(ids)<MIN_CELLS:
        for i in ids: by_id[i]['inference_reason']='too_few_cells_minimum_4'
        audit['status']='too_few_cells'; return result,audit,None
    w=queen_weights(ids,geometries)
    if w.islands: raise ValueError('Islands remain after exclusions')
    audit.update(components=int(w.n_components),component_sizes=dict(Counter(int(x) for x in w.component_labels)),
                 neighbours={i:sorted(w.neighbors[i]) for i in ids},binary_offdiagonal_verified=True)
    y=np.array([by_id[i]['mean_k'] for i in ids],dtype='float64')
    if np.ptp(y)==0 or np.var(y)<=np.finfo(float).eps:
        for i in ids: by_id[i]['inference_reason']='constant_temperature_zero_variance'
        audit['status']='constant_temperature'; return result,audit,None
    if len(y)*permutations*8>SIMULATION_LIMIT_BYTES:
        raise MemoryError('Annual simulations exceed the declared 512 MiB budget; choose a bounded whole-year B')
    with threadpool_limits(limits=1):
        analytical=G_Local(y,w,transform='B',star=True,permutations=0,n_jobs=1,seed=seed)
        expected_star=analytical.w.sparse.copy()
        if not np.all(expected_star.diagonal()==1) or not np.all(expected_star.data==1):
            raise ValueError('Gi* must include binary self exactly once')
        for i in ids:
            if analytical.w.neighbors[i].count(i)!=1 or analytical.w.weights[i][analytical.w.neighbors[i].index(i)]!=1:
                raise ValueError('Duplicate/missing/nonunit self weight')
        manual_g=(expected_star@y)/y.sum()
        cardinality=np.asarray(expected_star.sum(axis=1)).ravel()
        manual_denom=np.sqrt(np.var(y)*(len(y)*cardinality-cardinality**2)/(len(y)-1))
        with np.errstate(invalid='ignore',divide='ignore'):
            manual_z=((expected_star@y)-cardinality*y.mean())/manual_denom
        if not np.allclose(manual_g,analytical.Gs,rtol=0,atol=1e-14): raise ValueError('Observed Gi* sum mismatch')
        finite=np.isfinite(analytical.Zs)&(analytical.VGs>0)
        if not np.allclose(manual_z[finite],analytical.Zs[finite],rtol=0,atol=1e-6):
            raise ValueError('Library analytical Zs differ from independent binary Gi* formula')
        model=G_Local(y,w,transform='B',star=True,permutations=permutations,seed=seed,
                      n_jobs=1,keep_simulations=True,island_weight=0,alternative='greater')
    if model.sim.shape!=(permutations,len(ids)) or model.rGs.shape!=(len(ids),permutations) or not np.shares_memory(model.sim,model.rGs):
        raise ValueError('Unexpected simulation orientation/storage')
    if not np.array_equal(model.Gs,analytical.Gs): raise ValueError('Observed statistic changed during permutation setup')
    # esda 2.10 crand removes diagonal from the sparse cache IN PLACE, AFTER
    # extracting self_weights. Verify against our pristine pre-randomization copy.
    audit.update(self_inclusion_verified=True,final_star_cardinality_min=int(cardinality.min()),
                 final_star_cardinality_max=int(cardinality.max()),sim_shape=list(model.sim.shape),
                 simulation_bytes=int(model.sim.nbytes),library_sparse_diagonal_after_randomization=np.unique(model.w.sparse.diagonal()).tolist(),
                 library_diagonal_note='Installed crand extracts self weights then zeroes its sparse-cache diagonal; observed Gs and simulations verified against pristine self-inclusive graph')
    p,counts=upper_tail(model.Gs,model.sim)
    valid=finite&np.isfinite(model.Gs)&np.isfinite(p)&(model.sim.std(axis=0)>0)
    q=bh_adjust(p[valid]); valid_positions=np.flatnonzero(valid)
    for position,i in enumerate(ids):
        row=by_id[i]
        if valid[position]:
            row.update(test_valid=True,inference_status='tested',inference_reason='',
                       g_observed=float(model.Gs[position]),z=float(model.Zs[position]),
                       p_upper=float(p[position]),exceedance_count=int(counts[position]))
        else:
            row['inference_reason']='undefined_analytical_or_permutation_variance'
    for position,adjusted in zip(valid_positions,q):
        row=by_id[ids[position]]; row['q_bh']=float(adjusted); row['hot']=hotspot_flag(row['z'],row['q_bh'])
    sample=None
    if len(valid_positions):
        pos=int(valid_positions[len(valid_positions)//2]); i=ids[pos]
        sample=dict(cell_id=i,ordered_index=pos,mean_k=float(y[pos]),
                    neighbours=sorted(w.neighbors[i]),self_id=i,self_weight=1,
                    weights_with_self=sorted([*w.neighbors[i],i]),analytical_z=float(model.Zs[pos]),
                    manual_z=float(manual_z[pos]),g_observed=float(model.Gs[pos]),
                    simulation_values=model.sim[:,pos].tolist(),B=permutations,
                    exceedance_count=int(counts[pos]),p_upper=float(p[pos]),q_bh=by_id[i]['q_bh'])
    m=int(valid.sum()); pmin=1/(permutations+1)
    audit.update(status='ok' if m else 'no_valid_statistics',tested=m,
                 minimum_attainable_p=pmin,min_rank_at_p_floor_to_pass_bh=int(np.ceil(m*pmin/ALPHA)) if m else None,
                 observed_bh_rejections=int(sum(r['hot'] is True for r in result)),
                 p_at_floor=int(np.count_nonzero(p[valid]==pmin)),
                 runtime_seconds=time.monotonic()-started)
    del model,analytical; gc.collect()
    return result,audit,sample


def persistence(rows,cell_ids,years=YEARS):
    lookup={}
    for row in rows:
        key=(row['cell_id'],int(row['year']))
        if key in lookup: raise ValueError('Duplicate annual persistence key')
        lookup[key]=row
    output=[]
    for i in sorted(cell_ids):
        found={y:lookup.get((i,y)) for y in years}
        eligible=[y for y,r in found.items() if r is not None and r['coverage_eligible']]
        tested=[y for y,r in found.items() if r is not None and r['test_valid']]
        hot=[y for y,r in found.items() if r is not None and r['test_valid'] and r['hot'] is True]
        defined=len(eligible)==len(years) and len(tested)==len(years)
        output.append(dict(cell_id=i,eligible_years=len(eligible),tested_years=len(tested),hot_years=len(hot),
                           persistent=bool(len(hot)>=3) if defined else None,
                           persistence_status='defined' if defined else 'undefined_coverage_or_missing_years' if len(eligible)<len(years) else 'undefined_untested_years',
                           missing_coverage_years=','.join(str(y) for y in years if y not in eligible),
                           missing_test_years=','.join(str(y) for y in years if y not in tested),
                           hotspot_year_list=','.join(map(str,hot))))
    return output


def annual_summary(year,rows,audit):
    eligible=sum(r['coverage_eligible'] for r in rows); tested=sum(r['test_valid'] for r in rows)
    return dict(year=int(year),cells=len(rows),coverage_eligible=eligible,coverage_excluded=len(rows)-eligible,
                tested=tested,inference_excluded_eligible=eligible-tested,
                hot=sum(r['hot'] is True for r in rows),tested_nonhot=sum(r['hot'] is False for r in rows),
                hot_undefined=sum(r['hot'] is None for r in rows),islands=len(audit['island_ids']),
                components=audit['components'],B=audit['B'],seed=audit['seed'],status=audit['status'])


def write_gpkg(path,layer,rows,features,crs):
    import fiona
    geometry={f['properties']['cell_id']:f['geometry'] for f in features}
    fields={}
    for key in rows[0]:
        values=[r[key] for r in rows if r[key] is not None]
        example=values[0] if values else None
        fields[key]='str' if isinstance(example,str) else 'int' if isinstance(example,(int,bool)) else 'float'
    # Nullable flags must remain typed even when every value is undefined.
    for key in ('hot','persistent'):
        if key in fields: fields[key]='int'
    with fiona.open(path,'w',driver='GPKG',layer=layer,crs=crs,schema=dict(geometry='Polygon',properties=fields)) as dst:
        dst.writerecords(dict(geometry=geometry[r['cell_id']],properties={k:int(v) if isinstance(v,bool) else v for k,v in r.items()}) for r in rows)


def execute(args):
    from .thermal_inputs import resolve_temperatures
    from .validate import validate as validate_grid
    from .hotspot_validation import validate_run
    output=Path(args.output)
    if output.exists(): raise FileExistsError(output)
    grid,aoi,config=load_contract(args.root)
    eligible=eligible_pixels(grid,aoi)
    features,_=validate_grid(args.root/'analysis/change/cells.gpkg',grid,eligible)
    if args.mode=='pilot':
        p=config['pilot_grid']; features=select_window(grid,features,row=p['row_offset'],col=p['col_offset'],height=p['height'],width=p['width'])
    sources,input_audit=resolve_temperatures(args.root,args.data_dir,grid,args.env_version,args.download_ee)
    years=(2020,) if args.mode=='pilot' else YEARS
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.hotspots-',dir=output.parent) as temporary:
        stage=Path(temporary)/'run'; stage.mkdir(); (stage/'weights').mkdir(); (stage/'samples').mkdir()
        annual=[]; summaries=[]
        for year in years:
            print(f'Aggregating and testing real {year}, B={args.permutations}',flush=True)
            rows=aggregate_year(year,sources[year],grid,features,eligible)
            rows,audit,sample=infer_year(rows,features,permutations=args.permutations,seed=args.seed)
            annual.extend(rows); summaries.append(annual_summary(year,rows,audit))
            (stage/'weights'/f'{year}.json').write_text(json.dumps(audit,indent=2)+'\n')
            if sample: (stage/'samples'/f'{year}.json').write_text(json.dumps(sample,indent=2)+'\n')
            print(json.dumps(summaries[-1]),flush=True)
        persisted=persistence(annual,[f['properties']['cell_id'] for f in features])
        write_csv(stage/'annual_cells.csv',annual); write_csv(stage/'annual_summary.csv',summaries)
        write_csv(stage/'persistence.csv',persisted)
        exclusions=[dict(year=r['year'],cell_id=r['cell_id'],coverage_eligible=r['coverage_eligible'],test_valid=r['test_valid'],
                         coverage_reason=r['coverage_reason'],inference_reason=r['inference_reason']) for r in annual if not r['test_valid']]
        if exclusions: write_csv(stage/'excluded_cells.csv',exclusions)
        else:
            (stage/'excluded_cells.csv').write_text('year,cell_id,coverage_eligible,test_valid,coverage_reason,inference_reason\n')
        write_gpkg(stage/'hotspot_cells.gpkg','hotspot_cells',annual,features,grid.crs)
        write_gpkg(stage/'persistence.gpkg','persistence',persisted,features,grid.crs)
        (stage/'input_audit.json').write_text(json.dumps(input_audit,indent=2)+'\n')
        source_paths=[*sorted((args.root/'analysis/change').glob('*.py')),args.root/'gee/prep/final.py',args.root/'gee/prep/pilot.py']
        sha={str(p.relative_to(args.root)):fingerprint(p) for p in source_paths}
        for path in sha:
            target=stage/'source_snapshot'/path; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(args.root/path,target)
        provenance=code_provenance(args.root)
        run=dict(run_id=args.run_id,created_at_utc=datetime.now(timezone.utc).isoformat(),implementer='Dayal Gupta',workstream='Pulkit Pandey original assignment',
                 mode=args.mode,years=list(years),env_version=args.env_version,scope='pilot_global_cells' if args.mode=='pilot' else 'final',
                 grid_id=grid.grid_id,source_grid_id=grid.source_grid_id,aoi_version=grid.aoi_version,crs=grid.crs,
                 source_grid_transform=list(grid.affine)[:6],source_dimensions=[grid.width,grid.height],
                 season='Navya January 1 inclusive to May 1 exclusive; 2025 Landsat 9 only',
                 units=dict(source='Celsius (lst_c)',Gi_star='Kelvin: retained mean_c+273.15; never convert nodata'),
                 coverage='Valid finite unmasked LST pixels / eligible in-AOI source centres; retain >=0.5; no optical/joint mask',
                 weights=dict(kind='Queen',transform='B',star=True,self_weight=1,island_policy='exclude before rebuilding annual weights',
                              sort='cell_id and sorted neighbours',disconnected_components='one annual conditional-null population and BH family'),
                 significance=dict(B=args.permutations,seed=args.seed,n_jobs=1,alpha=ALPHA,
                                   p_upper='(1 + count(actual simulated Gi* >= observed Gs))/(B+1)',
                                   z='library analytical G_Local.Zs, independently checked; not z_sim',
                                   bh='separately each year over finite tested cells',hot='z>0 AND q_bh<=0.05'),
                 persistence='coverage eligible and valid test in all five target years, hot in >=3/5; otherwise NULL',
                 persistence_counts=dict(defined=sum(r['persistent'] is not None for r in persisted),persistent=sum(r['persistent'] is True for r in persisted),
                                         nonpersistent=sum(r['persistent'] is False for r in persisted),undefined=sum(r['persistent'] is None for r in persisted)),
                 software={p:importlib.metadata.version(p) for p in ('numpy','scipy','rasterio','fiona','esda','libpysal','numba','geopandas','earthengine-api')},
                 python=sys.version,code=dict(base_commit=provenance['git_head_commit'],producing_commit=provenance['producing_code_commit'],
                                            state=provenance['producing_code_state'],sha256=sha),
                 config_sha256={p:fingerprint(args.root/p) for p in ('config/grid.json','config/aoi.geojson','manifests/navya.csv','analysis/change/cells.gpkg')},
                 input_references={str(y):dict(path=str(sources[y].resolve()),sha256=fingerprint(sources[y])) for y in years},
                 command=[sys.executable,'-m','analysis.change.hotspots',*sys.argv[1:]],
                 official_references=['https://pysal.org/esda/stable/generated/esda.G_Local.html','https://pysal.org/libpysal/stable/generated/libpysal.weights.Queen.html'],
                 memory_policy='one annual sim array <=512 MiB; reduce inclusive upper-tail counts in 128-cell chunks; retain one sample vector only',
                 output_sha256={str(p.relative_to(stage)):fingerprint(p) for p in stage.rglob('*') if p.is_file() and 'source_snapshot' not in p.parts})
        (stage/'run.json').write_text(json.dumps(run,indent=2)+'\n')
        checks=validate_run(stage,grid,features)
        (stage/'validation_summary.json').write_text(json.dumps(checks,indent=2)+'\n')
        if output.exists(): raise FileExistsError(output)
        stage.rename(output)
    print(json.dumps(dict(output=str(output.resolve()),persistence=run['persistence_counts'],validated=checks['passed'])),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    run=sub.add_parser('run'); run.add_argument('--root',type=Path,default=ROOT)
    run.add_argument('--data-dir',type=Path,default=Path(os.getenv('GIS_DATA_DIR',ROOT/'GIS_DATA_DIR')))
    run.add_argument('--env-version',required=True); run.add_argument('--mode',choices=('pilot','all'),required=True)
    run.add_argument('--permutations',type=int,default=999); run.add_argument('--seed',type=int,default=42)
    run.add_argument('--run-id',required=True); run.add_argument('--output',type=Path,required=True); run.add_argument('--download-ee',action='store_true')
    val=sub.add_parser('validate'); val.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.command=='run': execute(args)
    else:
        from .hotspot_validation import validate_run
        print(json.dumps(validate_run(args.output),indent=2))


if __name__=='__main__': main()
