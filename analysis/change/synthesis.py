"""Endpoint LULC transitions inside/outside definitive persistent heat cells."""
import json
import os
from pathlib import Path
import tempfile

import numpy as np
import rasterio

from .grid import check_alignment,fingerprint
from .lulc_inputs import class_validity,windows
from .scale_grid import pixel_groups
from .transitions import read_csv,write_csv,transition_counts,builtup_summary

GROUPS={1:'persistent',0:'nonpersistent'}


def count_group_transitions(old,new,eligible,groups,old_mask=None,new_mask=None):
    old,new,eligible,groups=map(np.asarray,(old,new,eligible,groups))
    if not (old.shape==new.shape==eligible.shape==groups.shape) or eligible.dtype!=bool:
        raise ValueError('Aligned arrays and Boolean eligibility required')
    valid=eligible&class_validity(old,old_mask)&class_validity(new,new_mask)
    matrices={}
    for code in GROUPS:
        mask=valid&(groups==code)
        matrices[code]=np.bincount((old[mask].astype('int64')-1)*4+new[mask].astype('int64')-1,minlength=16).reshape(4,4)
    restricted=valid&(groups>=0)
    reference,_,_,n=transition_counts(old,new,restricted,old_mask=old_mask,new_mask=new_mask)
    if not np.array_equal(matrices[0]+matrices[1],reference) or int(reference.sum())!=n:
        raise ValueError('Grouped transitions differ from restricted Phase 2 algorithm')
    exclusions=dict(eligible=int(eligible.sum()),missing_endpoint=int((eligible&~valid).sum()),
                    incomplete_thermal_coverage=int((valid&(groups==-2)).sum()),
                    untested_or_undefined_persistence=int((valid&(groups==-3)).sum()),
                    missing_persistence_record=int((valid&(groups==-4)).sum()),
                    persistent=int((valid&(groups==1)).sum()),nonpersistent=int((valid&(groups==0)).sum()))
    if exclusions['eligible']!=sum(v for k,v in exclusions.items() if k!='eligible'):
        raise ValueError('Mutually exclusive synthesis footprint does not reconcile')
    return matrices,reference,exclusions


def group_tables(matrices,scale,run_id):
    total=matrices[0]+matrices[1]; transitions=[]; built=[]
    for code,name in GROUPS.items():
        matrix=matrices[code]; count=int(matrix.sum())
        for i in range(4):
            for j in range(4):
                n=int(matrix[i,j]); denominator=int(total[i,j])
                transitions.append(dict(run_id=run_id,scale_m=scale,y0=2005,y1=2025,group=name,
                    from_id=i+1,to_id=j+1,n_pixels=n,area_km2=n*.0009,
                    group_valid_n_pixels=count,group_valid_area_km2=count*.0009,
                    within_group_fraction=n/count if count else None,
                    transition_total_definitive_n_pixels=denominator,
                    share_of_transition_across_definitive_groups=n/denominator if denominator else None,
                    mask_basis='endpoint_valid_AND_definitive_five_year_persistence',
                    status='ok' if count else 'empty_group'))
        b=builtup_summary(matrix,2005,2025,.0009)
        b['status']='ok' if count else 'empty_group'
        built.append(dict(run_id=run_id,scale_m=scale,group=name,**b,
                          gross_gain_fraction_of_group=b['gross_gain_n_pixels']/count if count else None,
                          gross_loss_fraction_of_group=b['gross_loss_n_pixels']/count if count else None))
    return transitions,built


def run_synthesis(root,grid,features,eligible,persistence_path,output,scale,run_id,footprint_label='eligible_in_AOI'):
    output=Path(output)
    if output.exists(): raise FileExistsError(output)
    source_run=json.loads((Path(root)/'results/change/phase2/final/v1/run.json').read_text())
    if fingerprint(Path(root)/'results/change/phase2/final/v1/transitions.csv')!=source_run['output_sha256']['transitions.csv']:
        raise ValueError('Frozen Phase 2 transition reference changed')
    from .grid import load_contract
    from .lulc_inputs import resolve_inputs
    _,_,config=load_contract(root)
    portable,_=resolve_inputs(root,Path(os.getenv('GIS_DATA_DIR',Path(root)/'GIS_DATA_DIR')),grid,config,'aligned_v4',False)
    refs={year:dict(source_run['input_references'][str(year)],path=str(portable[year].resolve())) for year in (2005,2025)}
    for ref in refs.values():
        if fingerprint(ref['path'])!=ref['sha256']: raise ValueError('Frozen endpoint LULC bytes changed')
    persistence=read_csv(persistence_path)
    groups=pixel_groups(grid,features,persistence,eligible)
    matrices={c:np.zeros((4,4),dtype='int64') for c in GROUPS}
    restricted=np.zeros((4,4),dtype='int64'); counts={}
    with rasterio.open(refs[2005]['path']) as old,rasterio.open(refs[2025]['path']) as new:
        check_alignment(old,grid); check_alignment(new,grid)
        for window in windows(grid.height,grid.width):
            ys,xs=window.toslices()
            m,r,e=count_group_transitions(old.read(1,window=window),new.read(1,window=window),eligible[ys,xs],groups[ys,xs],
                                          old.read_masks(1,window=window),new.read_masks(1,window=window))
            for code in GROUPS: matrices[code]+=m[code]
            restricted+=r
            for k,v in e.items(): counts[k]=counts.get(k,0)+v
    transition,built=group_tables(matrices,scale,run_id)
    for row in transition+built: row['analysis_footprint']=footprint_label
    # Independent scalar counting over original endpoint arrays, not display overlap.
    from collections import Counter
    with rasterio.open(refs[2005]['path']) as old,rasterio.open(refs[2025]['path']) as new:
        a,b=old.read(1),new.read(1)
        valid=eligible&(old.read_masks(1)>0)&(new.read_masks(1)>0)&np.isin(a,[1,2,3,4])&np.isin(b,[1,2,3,4])
    direct=Counter((int(g),int(x),int(y)) for g,x,y in zip(groups[valid],a[valid],b[valid]) if g>=0)
    for row in transition:
        code=1 if row['group']=='persistent' else 0
        if row['n_pixels']!=direct[code,row['from_id'],row['to_id']]: raise ValueError('Independent scalar transition count mismatch')
    unrestricted=[r for r in read_csv(Path(root)/'results/change/phase2/final/v1/transitions.csv') if (r['y0'],r['y1'])==('2005','2025')]
    original=np.array([int(r['n_pixels']) for r in unrestricted]).reshape(4,4)
    same_footprint=counts['persistent']+counts['nonpersistent']==int(original.sum())
    if same_footprint and not np.array_equal(restricted,original): raise ValueError('Same-footprint Phase 2 totals differ')
    validation=dict(passed=True,independent_scalar_counts=True,restricted_phase2_reconciles=True,
                    matches_unrestricted_phase2=same_footprint,group_counts=counts,
                    reference_restricted_counts=restricted.tolist(),
                    sample=next((r for r in transition if r['group']=='persistent' and r['n_pixels'] and r['from_id']!=r['to_id']),transition[0]))
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.synthesis-',dir=output.parent) as temp:
        stage=Path(temp)/'run'; stage.mkdir()
        write_csv(stage/'hotspot_transitions.csv',transition); write_csv(stage/'builtup_by_persistence.csv',built)
        write_csv(stage/'footprint.csv',[dict(category=k,n_pixels=v,area_km2=v*.0009,
                    denominator='eligible AOI; missing endpoints excluded first, then coverage/test/record status') for k,v in counts.items()])
        (stage/'validation.json').write_text(json.dumps(validation,indent=2)+'\n')
        meta=dict(run_id=run_id,scale_m=scale,grid_id=features[0]['properties']['grid_id'],aoi_version=grid.aoi_version,
                  analysis_footprint=footprint_label,
                  source_grid_id=grid.source_grid_id,input_version='Parth aligned_v4',input_refs=refs,
                  persistence_path=str(Path(persistence_path).resolve()),persistence_sha256=fingerprint(persistence_path),
                  denominators=dict(within_group='transition pixels / endpoint-valid pixels in that definitive group',
                                    share_of_transition='group transition pixels / total same transition pixels across both definitive groups'),
                  exclusion_priority=['missing endpoint','incomplete thermal coverage','untested/undefined persistence','missing persistence record'],
                  code_commit=__import__('subprocess').check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
                  output_sha256={p.name:fingerprint(p) for p in stage.iterdir() if p.is_file()})
        (stage/'run.json').write_text(json.dumps(meta,indent=2)+'\n')
        # Reopen every row and verify both fractions with their declared denominator.
        reopened=read_csv(stage/'hotspot_transitions.csv')
        if len(reopened)!=32: raise ValueError('Expected both groups and all 16 transitions')
        for row in reopened:
            n=int(row['n_pixels']); group=int(row['group_valid_n_pixels']); total=int(row['transition_total_definitive_n_pixels'])
            if not np.isclose(float(row['area_km2']),n*.0009,rtol=0,atol=1e-10): raise ValueError('Synthesis area mismatch')
            for key,d in [('within_group_fraction',group),('share_of_transition_across_definitive_groups',total)]:
                if (not d and row[key]!='') or (d and not np.isclose(float(row[key]),n/d,rtol=0,atol=1e-14)):
                    raise ValueError('Synthesis denominator mismatch')
        stage.rename(output)
    return validation
