"""Windowed, reconciled mapped land-cover transitions (Pulkit Phase 2).

Implemented by Dayal Gupta. No hotspot, persistence or accuracy adjustment code.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import csv
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from pyproj import CRS

from .grid import ROOT, Grid, check_alignment, eligible_pixels, fingerprint, load_contract
from .validity import YEARS, class_validity

CLASSES = (1,2,3,4)
PAIRS = ((2005,2010),(2010,2015),(2015,2020),(2020,2025),(2005,2025))


def pixel_area_km2(grid):
    crs = CRS.from_user_input(grid.crs)
    if not crs.is_projected or any(axis.unit_name != 'metre' for axis in crs.axis_info[:2]):
        raise ValueError('Projected metre units required for full-pixel area')
    a,b,_,d,e,_ = grid.affine[:6]
    determinant = abs(a*e-b*d)
    if (a,b,d,e) != (30,0,0,-30) or not math.isclose(determinant,900,rel_tol=0,abs_tol=1e-9):
        raise ValueError('Expected north-up 30 m source grid with 900 m2 pixel determinant')
    return determinant/1_000_000


def transition_counts(old, new, eligible, *, old_mask=None, new_mask=None):
    """Fixed 4×4 rows=start, columns=end, with integer counts and zero entries."""
    old, new = np.ma.asarray(old), np.ma.asarray(new)
    eligible = np.asarray(eligible)
    if old.shape != new.shape or old.shape != eligible.shape or eligible.dtype != bool:
        raise ValueError('Same-shaped classes and Boolean eligible mask required')
    old_valid = class_validity(old, old_mask)
    new_valid = class_validity(new, new_mask)
    valid = eligible & old_valid & new_valid
    before = np.ma.getdata(old)[valid].astype('int64')
    after = np.ma.getdata(new)[valid].astype('int64')
    counts = np.bincount((before-1)*4+after-1,minlength=16).reshape(4,4).astype('int64')
    start = np.array([np.count_nonzero(before==c) for c in CLASSES],dtype='int64')
    end = np.array([np.count_nonzero(after==c) for c in CLASSES],dtype='int64')
    return counts, start, end, int(valid.sum())


def builtup_summary(matrix, y0, y1, area):
    if y1 <= y0 or np.shape(matrix) != (4,4):
        raise ValueError('Forward comparison and 4x4 matrix required')
    total = int(np.sum(matrix))
    start = int(matrix[0,:].sum()); end = int(matrix[:,0].sum())
    gain = int(matrix[1:,0].sum()); loss = int(matrix[0,1:].sum())
    net = gain-loss
    return dict(status='ok' if total else 'no_data', comparison_n_pixels=total,
                comparison_area_km2=total*area, start_builtup_n_pixels=start,
                end_builtup_n_pixels=end, unchanged_builtup_n_pixels=int(matrix[0,0]),
                gross_gain_n_pixels=gain, gross_loss_n_pixels=loss, net_change_n_pixels=net,
                start_builtup_area_km2=start*area,end_builtup_area_km2=end*area,
                unchanged_builtup_area_km2=int(matrix[0,0])*area,
                gross_gain_km2=gain*area,gross_loss_km2=loss*area,net_change_km2=net*area,
                annual_net_change_km2=net*area/(y1-y0) if total else None,
                percent_change_from_start=100*net/start if total and start else None)


def reconcile(matrix, start, end, total, area):
    """Independent count/marginal checks, then floating-point area checks."""
    gain=int(matrix[1:,0].sum()); loss=int(matrix[0,1:].sum())
    checks = dict(count_total=int(matrix.sum())==total,
                  start_marginals=bool(np.array_equal(matrix.sum(axis=1),start)),
                  end_marginals=bool(np.array_equal(matrix.sum(axis=0),end)),
                  gain_loss_identity=gain-loss==int(end[0])-int(start[0]),
                  diagonal_offdiagonal=int(np.trace(matrix))+int(matrix.sum()-np.trace(matrix))==total,
                  area_total=math.isclose(float((matrix*area).sum()),total*area,rel_tol=0,abs_tol=1e-9))
    if not all(checks.values()):
        raise ValueError(f'Transition reconciliation failed: {checks}')
    return dict(status='ok' if total else 'no_data',passed=True,**checks,
                unchanged_n_pixels=int(np.trace(matrix)),mapped_change_n_pixels=total-int(np.trace(matrix)))


def analyze(sources, grid, aoi, *, pairs=PAIRS, block_size=256, domain=None):
    """Stream aligned windows: only five small tiles, never five full rasters."""
    import rasterio
    from .lulc_inputs import windows
    if set(sources) != set(YEARS) or any(y not in YEARS for pair in pairs for y in pair):
        raise ValueError('All five target-year sources and supported pair years required')
    area = pixel_area_km2(grid)
    domain = domain or dict(row=0,col=0,height=grid.height,width=grid.width)
    grid.window(**domain)
    result = dict(eligible_n_pixels=0,all_years_common_n_pixels=0,pixel_area_km2=area,
                  pairs={p:dict(matrix=np.zeros((4,4),dtype='int64'),start=np.zeros(4,dtype='int64'),
                                end=np.zeros(4,dtype='int64'),n_pixels=0) for p in pairs},
                  common_class_counts={y:np.zeros(4,dtype='int64') for y in YEARS})
    with ExitStack() as stack:
        datasets={y:stack.enter_context(rasterio.open(p)) for y,p in sources.items()}
        for source in datasets.values():
            check_alignment(source,grid)
            if source.count != 1 or source.nodata != 0 or source.dtypes != ('uint8',) or source.descriptions != ('class_id',):
                raise ValueError('Every input must be a single Byte class_id band, nodata=0')
        for window in windows(domain['height'],domain['width'],block_size,row=domain['row'],col=domain['col']):
            affine,height,width=grid.window(int(window.row_off),int(window.col_off),int(window.height),int(window.width))
            tile_grid=Grid(grid.source_grid_id,grid.aoi_version,grid.crs,affine,width,height)
            eligible=eligible_pixels(tile_grid,aoi)
            values={y:ds.read(1,window=window) for y,ds in datasets.items()}
            masks={y:ds.read_masks(1,window=window) for y,ds in datasets.items()}
            validity={y:class_validity(values[y],masks[y],datasets[y].nodata) for y in YEARS}
            common=eligible.copy()
            for valid in validity.values(): common &= valid
            result['eligible_n_pixels']+=int(eligible.sum())
            result['all_years_common_n_pixels']+=int(common.sum())
            for year in YEARS:
                result['common_class_counts'][year]+=np.array([np.count_nonzero(common & (values[year]==c)) for c in CLASSES],dtype='int64')
            for y0,y1 in pairs:
                matrix,start,end,n=transition_counts(values[y0],values[y1],eligible,old_mask=masks[y0],new_mask=masks[y1])
                pair=result['pairs'][y0,y1]
                pair['matrix']+=matrix; pair['start']+=start; pair['end']+=end; pair['n_pixels']+=n
    for pair in result['pairs'].values():
        pair['validation']=reconcile(pair['matrix'],pair['start'],pair['end'],pair['n_pixels'],area)
    totals=[int(result['common_class_counts'][y].sum()) for y in YEARS]
    if any(n != result['all_years_common_n_pixels'] for n in totals):
        raise ValueError('All-years common class denominators differ')
    result['common_validation']=dict(passed=True,identical_denominators=True,
                                    status='ok' if totals[0] else 'no_data',counts_by_year=dict(zip(YEARS,totals)))
    return result


def tables(result, grid, version, run_id, scope):
    common=dict(scope=scope,grid_id=grid.source_grid_id,aoi_version=grid.aoi_version,
                input_version=version,run_id=run_id,input_scope='final')
    transitions=[]; class_area=[]; changes=[]; coverage=[]; validation=[]
    area=result['pixel_area_km2']; eligible=result['eligible_n_pixels']; shared=result['all_years_common_n_pixels']
    for (y0,y1),pair in result['pairs'].items():
        n=pair['n_pixels']; meta=dict(common,y0=y0,y1=y1,mask_basis='pairwise')
        for i,from_id in enumerate(CLASSES):
            for j,to_id in enumerate(CLASSES):
                count=int(pair['matrix'][i,j])
                transitions.append(dict(meta,from_id=from_id,to_id=to_id,n_pixels=count,area_km2=count*area,status=pair['validation']['status']))
        for year,position,counts in [(y0,'start',pair['start']),(y1,'end',pair['end'])]:
            for c,count in zip(CLASSES,counts):
                class_area.append(dict(meta,year=year,position=position,class_id=c,n_pixels=int(count),
                                       area_km2=int(count)*area,footprint_n_pixels=n,status='ok' if n else 'no_data'))
        changes.append(dict(meta,**builtup_summary(pair['matrix'],y0,y1,area),
                            eligible_n_pixels=eligible,valid_fraction=n/eligible if eligible else None))
        coverage.append(dict(meta,eligible_n_pixels=eligible,eligible_area_km2=eligible*area,
                             pair_valid_n_pixels=n,pair_valid_area_km2=n*area,
                             excluded_n_pixels=eligible-n,excluded_area_km2=(eligible-n)*area,
                             pair_valid_fraction=n/eligible if eligible else None,
                             all_years_common_n_pixels=shared,all_years_common_area_km2=shared*area,
                             all_years_common_fraction=shared/eligible if eligible else None,
                             status='ok' if n else 'no_data'))
        validation.append(dict(meta,**pair['validation'],n_pixels=n,area_km2=n*area))
    for year in YEARS:
        for c,count in zip(CLASSES,result['common_class_counts'][year]):
            class_area.append(dict(common,y0='',y1='',mask_basis='all_years_common',year=year,position='trend',
                                   class_id=c,n_pixels=int(count),area_km2=int(count)*area,
                                   footprint_n_pixels=shared,status='ok' if shared else 'no_data'))
    return dict(transitions=transitions,class_area=class_area,builtup_change=changes,
                comparison_coverage=coverage,validation=validation)


def write_csv(path, rows):
    if not rows:
        raise ValueError(f'No table rows: {path}')
    with Path(path).open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader(); writer.writerows(rows)


def read_csv(path):
    with Path(path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def validate_outputs(directory):
    """Reopen persisted tables and independently reconcile counts/marginals."""
    directory=Path(directory)
    run=json.loads((directory/'run.json').read_text())
    for filename,sha in run['output_sha256'].items():
        if fingerprint(directory/filename)!=sha:
            raise ValueError(f'Output bytes differ: {filename}')
    transition=read_csv(directory/'transitions.csv')
    classes=read_csv(directory/'class_area.csv')
    builtup=read_csv(directory/'builtup_change.csv')
    footprints=read_csv(directory/'comparison_coverage.csv')
    summaries=[]
    area=run['pixel_area_km2']
    for footprint in footprints:
        key=(footprint['y0'],footprint['y1'])
        rows=[r for r in transition if (r['y0'],r['y1'])==key]
        order=[(int(r['from_id']),int(r['to_id'])) for r in rows]
        if order != [(a,b) for a in CLASSES for b in CLASSES]:
            raise ValueError('Missing, duplicate or reordered transition combination')
        matrix=np.array([int(r['n_pixels']) for r in rows],dtype='int64').reshape(4,4)
        marginals=[]
        for position in ('start','end'):
            selected=[r for r in classes if r['mask_basis']=='pairwise' and (r['y0'],r['y1'])==key and r['position']==position]
            if [int(r['class_id']) for r in selected]!=list(CLASSES):
                raise ValueError('Missing class-area marginal')
            marginals.append(np.array([int(r['n_pixels']) for r in selected]))
        n=int(footprint['pair_valid_n_pixels'])
        check=reconcile(matrix,*marginals,n,area)
        selected=[r for r in builtup if (r['y0'],r['y1'])==key]
        if len(selected)!=1: raise ValueError('Missing/duplicate built-up row')
        expected=builtup_summary(matrix,int(key[0]),int(key[1]),area)
        for k,v in expected.items():
            actual=selected[0][k]
            if (v is None and actual!='') or (isinstance(v,str) and v!=actual) or (isinstance(v,(int,float)) and not math.isclose(float(actual),v,rel_tol=0,abs_tol=1e-9)):
                raise ValueError(f'Built-up output mismatch: {key}, {k}')
        if int(footprint['eligible_n_pixels'])-n!=int(footprint['excluded_n_pixels']):
            raise ValueError('Excluded count mismatch')
        if not math.isclose(float(footprint['pair_valid_area_km2']),n*area,rel_tol=0,abs_tol=1e-9):
            raise ValueError('Comparison area mismatch')
        for row in rows:
            if not math.isclose(float(row['area_km2']),int(row['n_pixels'])*area,rel_tol=0,abs_tol=1e-9):
                raise ValueError('Transition area conversion mismatch')
        summaries.append(dict(y0=int(key[0]),y1=int(key[1]),**check))
    denominators=[]
    for year in YEARS:
        rows=[r for r in classes if r['mask_basis']=='all_years_common' and int(r['year'])==year]
        if [int(r['class_id']) for r in rows]!=list(CLASSES): raise ValueError('Missing common-footprint class')
        n=sum(int(r['n_pixels']) for r in rows)
        if any(int(r['footprint_n_pixels'])!=n for r in rows): raise ValueError('Common denominator mismatch')
        denominators.append(n)
    if len(set(denominators))!=1 or any(int(r['all_years_common_n_pixels'])!=denominators[0] for r in footprints):
        raise ValueError('Trend and coverage common footprints differ')
    for row in classes:
        if not math.isclose(float(row['area_km2']),int(row['n_pixels'])*area,rel_tol=0,abs_tol=1e-9):
            raise ValueError('Class area conversion mismatch')
    return dict(reopened=True,passed=True,comparisons=summaries,
                common_footprint_n_pixels=denominators[0],common_denominators_identical=True,
                output_hashes_verified=True)


def code_provenance(root):
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
    files=[*sorted((Path(root)/'analysis/change').glob('*.py')),Path(root)/'gee/prep/final.py',Path(root)/'gee/prep/pilot.py']
    import hashlib
    hashes={str(p.relative_to(root)):fingerprint(p) for p in files}
    committed=True
    for path,sha in hashes.items():
        result=subprocess.run(['git','show',f'HEAD:{path}'],cwd=root,capture_output=True)
        if result.returncode or hashlib.sha256(result.stdout).hexdigest()!=sha: committed=False
    return dict(git_head_commit=commit,
                producing_code_commit=commit if committed else None,
                producing_code_state='source bytes verified against committed HEAD blobs' if committed else 'local code differs from HEAD; exact snapshots and SHA256 supplied',
                source_sha256=hashes)


def run_analysis(args):
    import rasterio
    from .lulc_inputs import resolve_inputs
    grid,aoi,config=load_contract(args.root)
    output=Path(args.output)
    if output.exists(): raise FileExistsError(f'Preserve versioned outputs: {output}')
    sources,audit=resolve_inputs(args.root,args.data_dir,grid,config,args.lulc_version,args.download_ee)
    pilot=config['pilot_grid']
    domain=(dict(row=pilot['row_offset'],col=pilot['col_offset'],height=pilot['height'],width=pilot['width'])
            if args.mode=='pilot' else dict(row=0,col=0,height=grid.height,width=grid.width))
    pairs=((2015,2020),) if args.mode=='pilot' else PAIRS
    result=analyze(sources,grid,aoi,pairs=pairs,block_size=args.block_size,domain=domain)
    scope='pilot_window_from_final' if args.mode=='pilot' else 'final'
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.phase2-',dir=output.parent) as temporary:
        stage=Path(temporary)/'run'; stage.mkdir()
        rows=tables(result,grid,args.lulc_version,args.run_id,scope)
        for name,values in rows.items(): write_csv(stage/(name+'.csv'),values)
        (stage/'input_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
        run=dict(run_id=args.run_id,created_at_utc=datetime.now(timezone.utc).isoformat(),
                 status='ok' if all(p['n_pixels'] for p in result['pairs'].values()) and result['all_years_common_n_pixels'] else 'no_data',
                 implementer='Dayal Gupta',original_workstream_assignment='Pulkit Pandey',
                 scope=scope,input_scope='final',input_version=args.lulc_version,
                 grid_id=grid.source_grid_id,aoi_version=grid.aoi_version,crs=grid.crs,
                 affine_ee=list(grid.affine)[:6],gdal_geotransform=list(grid.affine.to_gdal()),
                 source_width=grid.width,source_height=grid.height,analysis_window=domain,
                 years=list(YEARS),pairs=[list(p) for p in pairs],pixel_area_km2=result['pixel_area_km2'],
                 pixel_area_method='absolute affine determinant; projected metres; require 900 m2',
                 mask_rules=dict(eligible='Phase 1 inverse-WGS84 source pixel centres inside/on AOI and declared source domain',
                                 pairwise='eligible AND start mask>0 AND end mask>0 AND both classes in 1..4; nodata 0 excluded',
                                 all_years_common='eligible AND valid class and mask in every target year',
                                 invalid_class='unexpected unmasked/noninteger/nonfinite values are rejected, never recoded',
                                 pixel_area='full 900 m2 pixels, no fractional AOI boundary areas'),
                 all_years_common_validation=result['common_validation'],processing_block_size=args.block_size,
                 input_references={str(y):dict(path=str(p.resolve()),sha256=fingerprint(p),manifest_row=audit[i]['manifest_row']) for i,(y,p) in enumerate(sorted(sources.items()))},
                 config_sha256={p:fingerprint(args.root/p) for p in ('config/grid.json','config/aoi.geojson','config/classes.csv','manifests/parth.csv')},
                 command=[sys.executable,'-m','analysis.change.transitions',*sys.argv[1:]],
                 software=dict(python=platform.python_version(),packages={p:importlib.metadata.version(p) for p in ('numpy','rasterio','pyproj','shapely','earthengine-api')},gdal=rasterio.__gdal_version__),
                 code=code_provenance(args.root),limitations=[
                     'Mapped transitions inherit classification error; spectral labels are not independent external validation',
                     'Agriculture/barren and water test support is weak or absent in multiple years',
                     'Source-season/execution provenance and consumer/team acceptance remain unconfirmed'])
        for path,sha in run['code']['source_sha256'].items():
            target=stage/'source_snapshot'/path; target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(args.root/path,target)
            if fingerprint(target)!=sha: raise ValueError('Source changed while snapshotting')
        run['output_sha256']={p.name:fingerprint(p) for p in stage.glob('*.csv')}
        run['output_sha256']['input_audit.json']=fingerprint(stage/'input_audit.json')
        (stage/'run.json').write_text(json.dumps(run,indent=2)+'\n')
        check=validate_outputs(stage)
        (stage/'validation_summary.json').write_text(json.dumps(check,indent=2)+'\n')
        stage.rename(output)  # Complete directory becomes visible only after all checks pass.
    print(json.dumps(dict(output=str(output.resolve()),run_id=args.run_id,status=run['status'],reopened=check['reopened'],pairs=len(pairs),eligible=result['eligible_n_pixels'],common=result['all_years_common_n_pixels'])))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    run=commands.add_parser('run',help='Verify inputs, process windows and atomically publish a new versioned run')
    run.add_argument('--root',type=Path,default=ROOT)
    run.add_argument('--data-dir',type=Path,default=Path(os.getenv('GIS_DATA_DIR',ROOT/'GIS_DATA_DIR')))
    run.add_argument('--lulc-version',required=True)
    run.add_argument('--mode',choices=('pilot','all'),required=True)
    run.add_argument('--run-id',required=True)
    run.add_argument('--output',type=Path,required=True)
    run.add_argument('--block-size',type=int,default=256)
    run.add_argument('--download-ee',action='store_true',help='Read original exact-grid classes/masks into separate consumer cache')
    validate=commands.add_parser('validate',help='Reopen persisted tables and reconcile independently')
    validate.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='validate': print(json.dumps(validate_outputs(args.output),indent=2))
    else: run_analysis(args)


if __name__=='__main__': main()
