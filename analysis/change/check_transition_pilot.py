"""Independent real-pilot cross-check using Python Counter and explicit pixels."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.windows import Window

from .grid import ROOT, fingerprint, load_contract
from .transitions import read_csv, validate_outputs


def check(root, directory):
    directory=Path(directory)
    run=json.loads((directory/'run.json').read_text())
    if run['scope']!='pilot_window_from_final' or run['pairs']!=[[2015,2020]]:
        raise ValueError('Expected a recorded real 2015-2020 pilot run')
    grid,aoi,config=load_contract(root)
    for path,sha in run['config_sha256'].items():
        if fingerprint(Path(root)/path)!=sha: raise ValueError('Pilot configuration changed')
    domain=run['analysis_window']
    window=Window(domain['col'],domain['row'],domain['width'],domain['height'])
    arrays={}; masks={}
    for year in (2015,2020):
        reference=run['input_references'][str(year)]
        if fingerprint(reference['path'])!=reference['sha256']: raise ValueError('Pilot source bytes changed')
        with rasterio.open(reference['path']) as source:
            arrays[year]=source.read(1,window=window)
            masks[year]=source.read_masks(1,window=window)>0
            determinant=abs(source.transform.a*source.transform.e-source.transform.b*source.transform.d)
    # Independent calculation of centre inclusion; no Phase 1 eligibility helper.
    rr,cc=np.meshgrid(np.arange(domain['row'],domain['row']+domain['height']),
                      np.arange(domain['col'],domain['col']+domain['width']),indexing='ij')
    x=grid.affine.c+(cc+.5)*grid.affine.a
    y=grid.affine.f+(rr+.5)*grid.affine.e
    lon,lat=Transformer.from_crs(grid.crs,4326,always_xy=True).transform(x,y)
    west,south,east,north=aoi.bounds
    eligible=(lon>=west)&(lon<=east)&(lat>=south)&(lat<=north)
    valid=eligible&masks[2015]&masks[2020]&np.isin(arrays[2015],[1,2,3,4])&np.isin(arrays[2020],[1,2,3,4])
    counter=Counter((int(a),int(b)) for a,b in zip(arrays[2015][valid],arrays[2020][valid]))
    rows=read_csv(directory/'transitions.csv')
    if len(rows)!=16 or any(int(r['n_pixels'])!=counter[int(r['from_id']),int(r['to_id'])] for r in rows):
        raise ValueError('Independent real-pilot Counter differs from output')
    if determinant!=900 or any(not np.isclose(float(r['area_km2']),int(r['n_pixels'])*determinant/1e6,rtol=0,atol=1e-12) for r in rows):
        raise ValueError('Pilot pixel area differs')
    footprint=read_csv(directory/'comparison_coverage.csv')[0]
    if int(footprint['pair_valid_n_pixels'])!=int(valid.sum()) or int(footprint['eligible_n_pixels'])!=int(eligible.sum()):
        raise ValueError('Independent pilot footprint mismatch')
    common=eligible.copy()
    for reference in run['input_references'].values():
        with rasterio.open(reference['path']) as source:
            values=source.read(1,window=window)
            common&=(source.read_masks(1,window=window)>0)&np.isin(values,[1,2,3,4])
    if int(footprint['all_years_common_n_pixels'])!=int(common.sum()):
        raise ValueError('Independent common footprint mismatch')
    for year in run['years']:
        with rasterio.open(run['input_references'][str(year)]['path']) as source:
            values=source.read(1,window=window)
        direct=Counter(int(c) for c in values[common])
        classes=[r for r in read_csv(directory/'class_area.csv') if r['mask_basis']=='all_years_common' and int(r['year'])==year]
        if any(int(r['n_pixels'])!=direct[int(r['class_id'])] for r in classes):
            raise ValueError('Independent common-footprint class counts differ')
    samples=[]
    for old,new in sorted(counter):
        r,c=np.argwhere(valid&(arrays[2015]==old)&(arrays[2020]==new))[0]
        samples.append(dict(global_row=int(r+domain['row']),global_col=int(c+domain['col']),
                            old_class=int(old),new_class=int(new),eligible=bool(eligible[r,c]),
                            start_mask=bool(masks[2015][r,c]),end_mask=bool(masks[2020][r,c]),pair_valid=bool(valid[r,c])))
    # Retain all values/masks from an explicit 8x12 window as inspectable evidence.
    small_rows,small_cols=8,12
    direct_small=Counter((int(a),int(b)) for a,b in zip(arrays[2015][:small_rows,:small_cols][valid[:small_rows,:small_cols]],
                                                     arrays[2020][:small_rows,:small_cols][valid[:small_rows,:small_cols]]))
    evidence=dict(evidence_kind='real data; independent Python Counter, inverse-WGS84 eligibility and direct per-class counting',
                  passed=True,source_run_id=run['run_id'],window=domain,eligible_n_pixels=int(eligible.sum()),
                  pair_valid_n_pixels=int(valid.sum()),all_years_common_n_pixels=int(common.sum()),
                  pixel_area_m2=determinant,all_16_transition_counts_match=True,
                  common_class_counts_match=True,persisted_tables=validate_outputs(directory),
                  sampled_pixels=samples,
                  small_window=dict(global_row=domain['row'],global_col=domain['col'],height=small_rows,width=small_cols,
                                    old_classes=arrays[2015][:small_rows,:small_cols].tolist(),new_classes=arrays[2020][:small_rows,:small_cols].tolist(),
                                    pair_valid=valid[:small_rows,:small_cols].tolist(),
                                    transitions=[dict(from_id=a,to_id=b,n_pixels=direct_small[a,b],area_km2=direct_small[a,b]*.0009) for a in (1,2,3,4) for b in (1,2,3,4)]))
    return evidence


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--output',type=Path,required=True,help='Existing pilot run directory')
    args=parser.parse_args()
    evidence=check(args.root,args.output)
    path=args.output/'pilot_independent_check.json'
    if path.exists(): raise FileExistsError(path)
    path.write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps({k:evidence[k] for k in ('passed','eligible_n_pixels','pair_valid_n_pixels','all_years_common_n_pixels','all_16_transition_counts_match')}))


if __name__=='__main__': main()
