"""600 m inference, hotspot-transition synthesis and area-based scale checks."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import fiona
import numpy as np
import shapely
from shapely.geometry import shape

from .grid import ROOT,load_contract,eligible_pixels,fingerprint,write_cells
from .hotspots import aggregate_year,infer_year,annual_summary,persistence,write_gpkg
from .hotspot_validation import validate_run,annual_rows
from .scale_grid import scale_cells,pixel_groups
from .synthesis import run_synthesis
from .thermal_inputs import resolve_temperatures
from .transitions import write_csv,read_csv
from .lulc_inputs import YEARS


def read_features(path,layer='cells'):
    with fiona.open(path,layer=layer) as src:
        return [dict(properties=dict(f['properties']),geometry=dict(f['geometry'])) for f in src]


def validate_scale(grid,features,eligible,block=20):
    assigned=np.zeros(grid.shape,dtype='uint8'); geometries=[]
    for f in features:
        p=f['properties']; r,c=p['source_row_start'],p['source_col_start']; rs,cs=p['source_row_stop'],p['source_col_stop']
        if r%block or c%block or rs!=min(r+block,grid.height) or cs!=min(c+block,grid.width): raise ValueError('Scale source window mismatch')
        if p['cell_id']!=f'S{block*30}_r{r//block:03d}_c{c//block:03d}': raise ValueError('Scale ID mismatch')
        count=int(eligible[r:rs,c:cs].sum())
        if count<=0 or count!=p['eligible_pixel_count']: raise ValueError('Scale denominator mismatch')
        geom=shape(f['geometry']); x,y=grid.affine.c+c*30,grid.affine.f-r*30
        if not geom.is_valid or geom.bounds!=(x,y-block*30,x+block*30,y) or geom.area!=(block*30)**2: raise ValueError('Scale geometry/alignment mismatch')
        assigned[r:rs,c:cs]+=1; geometries.append(geom)
    if not np.all(assigned[eligible]==1): raise ValueError('Scale mask partition mismatch')
    overlap=sum(g.area for g in geometries)-shapely.union_all(geometries).area
    if abs(overlap)>1e-6: raise ValueError('Scale squares overlap')
    return dict(passed=True,cells=len(features),eligible_pixels=int(eligible.sum()),overlap_area_m2=overlap,
                exact_source_partition=True,source_block=block,canonical_cell_size_m=block*30)


def run_scaled(root,grid,features,eligible,sources,audit,output,B,run_id):
    output=Path(output); output.mkdir(parents=True)
    (output/'weights').mkdir(); (output/'samples').mkdir()
    rows=[]; summaries=[]
    for year in YEARS:
        values=aggregate_year(year,sources[year],grid,features,eligible)
        values,weights,sample=infer_year(values,features,permutations=B,seed=42)
        rows+=values; summaries.append(annual_summary(year,values,weights))
        (output/'weights'/f'{year}.json').write_text(json.dumps(weights,indent=2)+'\n')
        if sample: (output/'samples'/f'{year}.json').write_text(json.dumps(sample,indent=2)+'\n')
        print(f'600m B={B}: '+json.dumps(summaries[-1]),flush=True)
    persisted=persistence(rows,[f['properties']['cell_id'] for f in features])
    write_csv(output/'annual_cells.csv',rows); write_csv(output/'annual_summary.csv',summaries); write_csv(output/'persistence.csv',persisted)
    excluded=[dict(year=r['year'],cell_id=r['cell_id'],coverage_reason=r['coverage_reason'],inference_reason=r['inference_reason']) for r in rows if not r['test_valid']]
    if excluded: write_csv(output/'excluded_cells.csv',excluded)
    else: (output/'excluded_cells.csv').write_text('year,cell_id,coverage_reason,inference_reason\n')
    write_gpkg(output/'hotspot_cells.gpkg','hotspot_cells',rows,features,grid.crs)
    write_gpkg(output/'persistence.gpkg','persistence',persisted,features,grid.crs)
    (output/'input_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
    primary=json.loads((root/'results/change/phase3/final/v1/run.json').read_text())
    run=dict(primary)
    run.update(run_id=run_id,created_at_utc=datetime.now(timezone.utc).isoformat(),mode='all',scope='final_600m',
               grid_id=features[0]['properties']['grid_id'],scale_m=600,source_pixel_block=20,
               persistence_counts=dict(defined=sum(r['persistent'] is not None for r in persisted),persistent=sum(r['persistent'] is True for r in persisted),
                                       nonpersistent=sum(r['persistent'] is False for r in persisted),undefined=sum(r['persistent'] is None for r in persisted)),
               significance=dict(primary['significance'],B=B),
               command=[sys.executable,'-m','analysis.change.phase4',*sys.argv[1:]],
               input_references={str(y):dict(path=str(sources[y].resolve()),sha256=fingerprint(sources[y])) for y in YEARS},
               config_sha256={p:fingerprint(root/p) for p in ('config/grid.json','config/aoi.geojson','analysis/change/phase4_config.json','manifests/navya.csv')},
               code=dict(producing_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
                         source_sha256={str(p.relative_to(root)):fingerprint(p) for p in (root/'analysis/change').glob('*.py')}),
               output_sha256={str(p.relative_to(output)):fingerprint(p) for p in output.rglob('*') if p.is_file()})
    (output/'run.json').write_text(json.dumps(run,indent=2)+'\n')
    check=validate_run(output,grid,features)
    (output/'validation_summary.json').write_text(json.dumps(check,indent=2)+'\n')
    return run


def area_comparison(grid,eligible,features300,features600,dir300,dir600):
    rows=[]
    annual={300:annual_rows(Path(dir300)/'annual_cells.csv'),600:annual_rows(Path(dir600)/'annual_cells.csv')}
    features={300:features300,600:features600}
    for scale in (300,600):
        for year in YEARS:
            values=[r for r in annual[scale] if r['year']==year]
            rows.append(dict(scale_m=scale,year=year,
                coverage_eligible_area_km2=sum(r['eligible_pixel_count'] for r in values if r['coverage_eligible'])*.0009,
                tested_eligible_area_km2=sum(r['eligible_pixel_count'] for r in values if r['test_valid'])*.0009,
                significant_hot_eligible_area_km2=sum(r['eligible_pixel_count'] for r in values if r['hot'] is True)*.0009,
                significant_hot_valid_LST_area_km2=sum(r['valid_pixel_count'] for r in values if r['hot'] is True)*.0009,
                eligible_source_pixels=sum(r['eligible_pixel_count'] for r in values),valid_LST_source_pixels=sum(r['valid_pixel_count'] for r in values),
                eligible_cells=sum(r['coverage_eligible'] for r in values),tested_cells=sum(r['test_valid'] for r in values),hot_cells=sum(r['hot'] is True for r in values)))
    persistence300=read_csv(Path(dir300)/'persistence.csv'); persistence600=read_csv(Path(dir600)/'persistence.csv')
    g300=pixel_groups(grid,features300,persistence300,eligible); g600=pixel_groups(grid,features600,persistence600,eligible)
    common=eligible&(g300>=0)&(g600>=0)
    summary=dict(common_definitively_tested_n_pixels=int(common.sum()),common_definitively_tested_area_km2=float(common.sum()*.0009),
                 persistent_300_area_km2=int((eligible&(g300==1)).sum())*.0009,persistent_600_area_km2=int((eligible&(g600==1)).sum())*.0009,
                 common_persistent_300_area_km2=int((common&(g300==1)).sum())*.0009,common_persistent_600_area_km2=int((common&(g600==1)).sum())*.0009,
                 overlap_persistent_common_area_km2=int((common&(g300==1)&(g600==1)).sum())*.0009,
                 different_persistence_common_area_km2=int((common&(g300!=g600)).sum())*.0009,
                 comparable_denominator='Eligible in-AOI 30m pixel centres with definitive five-year tests at both scales; no polygon display overlaps')
    return rows,summary


def run(root,output):
    root=Path(root); output=Path(output)
    if output.exists(): raise FileExistsError(output)
    grid,aoi,config=load_contract(root); eligible=eligible_pixels(grid,aoi)
    for parent in ('results/change/phase3/final/v1','results/change/phase3/sensitivity/b4999/v1'):
        saved=json.loads((root/parent/'run.json').read_text())
        for path,sha in saved['output_sha256'].items():
            if fingerprint(root/parent/path)!=sha: raise ValueError('Frozen Phase 3 artifact changed: '+path)
    features300=read_features(root/'analysis/change/cells.gpkg')
    features600=scale_cells(grid,eligible,20)
    sources,audit=resolve_temperatures(root,Path(os.getenv('GIS_DATA_DIR',root/'GIS_DATA_DIR')),grid,'final',False)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.phase4-',dir=output.parent) as temporary:
        stage=Path(temporary)/'run'; stage.mkdir(); (stage/'scale600').mkdir()
        write_cells(stage/'scale600/cells.gpkg',grid,features600)
        reopened=read_features(stage/'scale600/cells.gpkg')
        validation=validate_scale(grid,reopened,eligible)
        (stage/'scale600/grid_validation.json').write_text(json.dumps(validation,indent=2)+'\n')
        runs={}
        for B in (999,4999):
            runs[B]=run_scaled(root,grid,features600,eligible,sources,audit,stage/f'scale600/b{B}',B,f'phase4-600m-b{B}-v1')
        for label,features,persistence_path,scale in [
            ('300m_b999',features300,root/'results/change/phase3/final/v1/persistence.csv',300),
            ('300m_b4999',features300,root/'results/change/phase3/sensitivity/b4999/v1/persistence.csv',300),
            ('600m_b999',features600,stage/'scale600/b999/persistence.csv',600),
            ('600m_b4999',features600,stage/'scale600/b4999/persistence.csv',600)]:
            run_synthesis(root,grid,features,eligible,persistence_path,stage/'synthesis'/label,scale,'phase4-'+label+'-v1')
        for B,parent in ((999,root/'results/change/phase3/final/v1'),(4999,root/'results/change/phase3/sensitivity/b4999/v1')):
            common=eligible&(pixel_groups(grid,features300,read_csv(parent/'persistence.csv'),eligible)>=0)&(pixel_groups(grid,features600,read_csv(stage/f'scale600/b{B}/persistence.csv'),eligible)>=0)
            for scale,features,path in ((300,features300,parent/'persistence.csv'),(600,features600,stage/f'scale600/b{B}/persistence.csv')):
                run_synthesis(root,grid,features,common,path,stage/'common_footprint_synthesis'/f'{scale}m_b{B}',scale,
                              f'phase4-common-{scale}m-b{B}-v1','common_definitively_tested_source_pixels_at_300m_and_600m')
        primary_rows,primary_compare=area_comparison(grid,eligible,features300,features600,root/'results/change/phase3/final/v1',stage/'scale600/b999')
        high_rows,high_compare=area_comparison(grid,eligible,features300,features600,root/'results/change/phase3/sensitivity/b4999/v1',stage/'scale600/b4999')
        write_csv(stage/'scale_comparison_b999.csv',primary_rows); write_csv(stage/'scale_comparison_b4999.csv',high_rows)
        (stage/'common_footprint_b999.json').write_text(json.dumps(primary_compare,indent=2)+'\n')
        (stage/'common_footprint_b4999.json').write_text(json.dumps(high_compare,indent=2)+'\n')
        # Replace staging-only references in JSON metadata with final URIs.
        for path in stage.rglob('run.json'):
            text=path.read_text(); text=text.replace(str(stage.resolve()),str(output.resolve())); path.write_text(text)
        meta=dict(run_id='phase4-final-v1',producing_code_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
                  source_grid_id=grid.source_grid_id,aoi_version=grid.aoi_version,config_sha256=fingerprint(root/'analysis/change/phase4_config.json'),
                  grid600_validation=validation,persistence_600_primary=runs[999]['persistence_counts'],persistence_600_higher=runs[4999]['persistence_counts'],
                  shared_footprint_primary=primary_compare,shared_footprint_higher=high_compare,
                  denominators='Pixel-centre eligible area, 900m2 each; endpoint-valid & definitive-persistence groups only',
                  output_sha256={str(p.relative_to(stage)):fingerprint(p) for p in stage.rglob('*') if p.is_file()})
        (stage/'run.json').write_text(json.dumps(meta,indent=2)+'\n')
        stage.rename(output)
    print(json.dumps(meta,indent=2),flush=True)


def validate(output):
    output=Path(output); run=json.loads((output/'run.json').read_text())
    for path,sha in run['output_sha256'].items():
        if fingerprint(output/path)!=sha: raise ValueError('Phase4 output hash mismatch: '+path)
    grid,aoi,_=load_contract(); eligible=eligible_pixels(grid,aoi); features=read_features(output/'scale600/cells.gpkg')
    check=validate_scale(grid,features,eligible)
    annual={str(B):validate_run(output/f'scale600/b{B}',grid,features) for B in (999,4999)}
    for directory in [*(output/'synthesis').iterdir(),*(output/'common_footprint_synthesis').iterdir()]:
        meta=json.loads((directory/'run.json').read_text())
        for path,sha in meta['output_sha256'].items():
            if fingerprint(directory/path)!=sha: raise ValueError('Synthesis table changed')
    return dict(passed=True,grid=check,annual_reopened={B:v['passed'] for B,v in annual.items()},synthesis_reopened=True)


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    r=sub.add_parser('run'); r.add_argument('--root',type=Path,default=ROOT); r.add_argument('--output',type=Path,required=True)
    v=sub.add_parser('validate'); v.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.command=='run': run(args.root,args.output)
    else: print(json.dumps(validate(args.output),indent=2))


if __name__=='__main__': main()
