"""Actually recompute real pilots in a temporary clean clone and fresh environment."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np
from shapely.geometry import shape

from .grid import ROOT,load_contract,eligible_pixels,fingerprint
from .hotspots import persistence
from .hotspot_validation import annual_rows
from .phase4 import read_features
from .synthesis import run_synthesis
from .transitions import read_csv,write_csv


def compare_tables(reference,candidate,keys,fields,tolerance=1e-10):
    before={tuple(r[k] for k in keys):r for r in read_csv(reference)}
    after={tuple(r[k] for k in keys):r for r in read_csv(candidate)}
    if before.keys()!=after.keys(): raise ValueError('Reproduction table keys differ')
    for key,r in before.items():
        for field in fields:
            a,b=r[field],after[key][field]
            if a in ('','True','False') or b in ('','True','False'):
                if a!=b: raise ValueError(f'Reproduction null/status mismatch: {key}, {field}')
            elif not np.isclose(float(a),float(b),rtol=0,atol=tolerance):
                raise ValueError(f'Reproduction value mismatch: {key}, {field}, {a}, {b}')
    return dict(rows=len(before),keys_match=True,fields=list(fields),absolute_tolerance=tolerance,passed=True)


def frozen_step(output):
    output=Path(output); output.mkdir(parents=True)
    source=ROOT/'results/change/phase3/final/v1'
    run=json.loads((source/'run.json').read_text())
    for name,sha in run['output_sha256'].items():
        if fingerprint(source/name)!=sha: raise ValueError('Frozen annual output bytes changed')
    grid,aoi,_=load_contract(); eligible=eligible_pixels(grid,aoi); features=read_features(ROOT/'analysis/change/cells.gpkg')
    rows=persistence(annual_rows(source/'annual_cells.csv'),[f['properties']['cell_id'] for f in features])
    write_csv(output/'recomputed_persistence.csv',rows)
    check=compare_tables(source/'persistence.csv',output/'recomputed_persistence.csv',['cell_id'],['eligible_years','tested_years','hot_years','persistent'],0)
    synthesis=run_synthesis(ROOT,grid,features,eligible,output/'recomputed_persistence.csv',output/'synthesis',300,'isolated-frozen-synthesis')
    (output/'validation.json').write_text(json.dumps(dict(passed=True,persistence=check,synthesis=synthesis,
        annual_statistics='Frozen five-year statistics reused and SHA256-verified, not recomputed in this step'),indent=2)+'\n')


def reproduce(root,commit,output,data_dir):
    root,output,data_dir=Path(root),Path(output),Path(data_dir)
    if output.exists(): raise FileExistsError(output)
    started=time.monotonic(); work=Path(tempfile.mkdtemp(prefix='gis-phase4-reproduction-'))
    clone=work/'checkout'; env=work/'env'; data=work/'data'; results=work/'outputs'; logs=work/'logs'
    results.mkdir(); logs.mkdir()
    commands=[]
    def command(label,args,cwd=root,environ=None):
        print('Isolated reproduction: '+label,flush=True)
        with (logs/(label+'.txt')).open('w') as stream:
            r=subprocess.run([str(x) for x in args],cwd=cwd,env=environ,stdout=stream,stderr=subprocess.STDOUT)
        commands.append(dict(label=label,argv=[str(x) for x in args],cwd=str(cwd),returncode=r.returncode))
        if r.returncode: raise RuntimeError(f'{label} failed; inspect {logs/(label+".txt")}')
    command('clone',['git','clone','--no-hardlinks','--no-checkout',root,clone])
    command('checkout',['git','checkout','--detach',commit],clone)
    actual=subprocess.check_output(['git','rev-parse','HEAD'],cwd=clone,text=True).strip()
    clean_before=subprocess.check_output(['git','status','--porcelain'],cwd=clone,text=True)==''
    if actual!=commit or not clean_before: raise ValueError('Isolated source checkout is not clean/at requested commit')
    transfer=[]
    for folder in ('consumers/pulkit/lulc/aligned_v4','consumers/pulkit/thermal/final'):
        for source in sorted((data_dir/folder).iterdir()):
            if not source.is_file() or not (source.name.endswith('.tif') or source.name.endswith('.source.json')): continue
            target=data/folder/source.name; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(source,target)
            if fingerprint(source)!=fingerprint(target): raise ValueError('Isolated input transfer differs')
            transfer.append(dict(relative_path=str(target.relative_to(data)),source_path=str(source.resolve()),sha256=fingerprint(source)))
    if len([r for r in transfer if r['relative_path'].endswith('.tif')])!=10: raise ValueError('Expected five LULC and five LST consumer TIFFs')
    command('create_environment',[sys.executable,'-m','venv',env])
    python=env/'bin/python'
    command('install',[python,'-m','pip','install','-r',clone/'analysis/change/requirements-release.txt'],clone)
    environ=dict(os.environ,GIS_DATA_DIR=str(data),MPLCONFIGDIR=str(work/'mpl'),NUMBA_NUM_THREADS='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    command('tests',[python,'-m','pytest','tests','gee/thermal/tests','-q'],clone,environ)
    command('grid',[python,'-m','analysis.change.grid','--output',results/'cells.gpkg'],clone,environ)
    expected=read_features(root/'analysis/change/cells.gpkg'); rebuilt=read_features(results/'cells.gpkg')
    before={f['properties']['cell_id']:f for f in expected}; after={f['properties']['cell_id']:f for f in rebuilt}
    if before.keys()!=after.keys() or any(before[i]['properties']!=after[i]['properties'] or not shape(before[i]['geometry']).equals_exact(shape(after[i]['geometry']),0) for i in before):
        raise ValueError('Clean-checkout grid geometry/ID/attribute reproduction differs')
    command('transitions',[python,'-m','analysis.change.transitions','run','--lulc-version','aligned_v4','--mode','pilot',
                           '--run-id','isolated-phase4-transition','--output',results/'transitions'],clone,environ)
    command('transition_independent',[python,'-m','analysis.change.check_transition_pilot','--output',results/'transitions'],clone,environ)
    command('hotspots',[python,'-m','analysis.change.hotspots','run','--env-version','final','--mode','pilot','--permutations','999',
                        '--seed','42','--run-id','isolated-phase4-hotspot','--output',results/'hotspots'],clone,environ)
    command('frozen_persistence_synthesis',[python,'-m','analysis.change.reproduce_phase4','frozen','--output',results/'frozen'],clone,environ)
    checks={}
    checks['transitions']=compare_tables(root/'results/change/phase2/pilot/v1/transitions.csv',results/'transitions/transitions.csv',
        ['y0','y1','from_id','to_id'],['n_pixels','area_km2'],1e-12)
    checks['class_areas']=compare_tables(root/'results/change/phase2/pilot/v1/class_area.csv',results/'transitions/class_area.csv',
        ['mask_basis','y0','y1','year','position','class_id'],['n_pixels','area_km2','footprint_n_pixels'],1e-12)
    checks['hotspots']=compare_tables(root/'results/change/phase3/pilot/v1/annual_cells.csv',results/'hotspots/annual_cells.csv',
        ['year','cell_id'],['eligible_pixel_count','valid_pixel_count','valid_fraction','mean_c','mean_k','z','p_upper','q_bh','hot'],1e-9)
    checks['synthesis']=compare_tables(root/'results/change/phase4/final/v1/synthesis/300m_b999/hotspot_transitions.csv',results/'frozen/synthesis/hotspot_transitions.csv',
        ['group','from_id','to_id'],['n_pixels','area_km2','within_group_fraction','share_of_transition_across_definitive_groups'],1e-12)
    transition_run=json.loads((results/'transitions/run.json').read_text())
    hotspot_run=json.loads((results/'hotspots/run.json').read_text())
    if transition_run['code']['producing_code_commit']!=commit or hotspot_run['code']['producing_commit']!=commit:
        raise ValueError('Recomputed pilots do not identify the clean producing commit')
    clean_after=subprocess.check_output(['git','status','--porcelain'],cwd=clone,text=True)==''
    if not clean_after: raise ValueError('Reproduction modified its source checkout')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.reproduction-record-',dir=output.parent) as temporary:
        stage=Path(temporary)/'record'; stage.mkdir()
        shutil.copytree(logs,stage/'logs')
        for label,path in [('transition_run',results/'transitions/run.json'),('hotspot_run',results/'hotspots/run.json'),
                           ('transition_independent',results/'transitions/pilot_independent_check.json'),
                           ('hotspot_validation',results/'hotspots/validation_summary.json'),('frozen_validation',results/'frozen/validation.json')]:
            shutil.copyfile(path,stage/(label+'.json'))
        record=dict(passed=True,isolated_commit=commit,source_checkout_clean_before=clean_before,source_checkout_clean_after=clean_after,
                    work_directory=str(work),checkout=str(clone),environment=str(env),dependency_file_sha256=fingerprint(clone/'analysis/change/requirements-release.txt'),
                    commands=commands,input_transfers=transfer,input_resolution='Exact manifest-bound real consumer TIFFs copied into an isolated GIS_DATA_DIR; no credentials copied or cloud exports rerun',
                    grid=dict(cells=len(before),IDs_geometries_attributes_identical=True),checks=checks,
                    transition_window=dict(global_row=100,global_col=300,height=500,width=400,years=[2015,2020]),
                    hotspot_window=dict(global_row=100,global_col=300,height=500,width=400,year=2020,B=999,seed=42),
                    frozen_step='Five-year annual statistics reused from verified frozen commit, persistence and synthesis recomputed',
                    full_annual_Gi_statistics_recomputed=False,runtime_seconds=time.monotonic()-started)
        (stage/'reproduction.json').write_text(json.dumps(record,indent=2)+'\n'); stage.rename(output)
    print(json.dumps(dict(passed=True,commit=commit,output=str(output.resolve()),seconds=record['runtime_seconds'])),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    r=sub.add_parser('run'); r.add_argument('--root',type=Path,default=ROOT); r.add_argument('--commit',required=True)
    r.add_argument('--output',type=Path,required=True); r.add_argument('--data-dir',type=Path,default=Path(os.getenv('GIS_DATA_DIR',ROOT/'GIS_DATA_DIR')))
    f=sub.add_parser('frozen'); f.add_argument('--output',type=Path,required=True); args=p.parse_args()
    if args.command=='frozen': frozen_step(args.output)
    else: reproduce(args.root,args.commit,args.output,args.data_dir)


if __name__=='__main__': main()
