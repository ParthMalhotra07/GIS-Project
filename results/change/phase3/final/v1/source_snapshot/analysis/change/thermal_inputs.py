"""Read Navya's manifest products; never substitute Dayal's temperature band."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

import numpy as np
import rasterio
from rasterio.windows import Window

from .audit import records, local_candidates
from .grid import check_alignment, fingerprint
from .lulc_inputs import YEARS, windows
from gee.prep.final import download_tile


def inspect_temperature(path, grid, units):
    if units not in ('degC','celsius','Celsius'):
        raise ValueError(f'Producer does not declare Celsius for lst_c: {units}')
    with rasterio.open(path) as source:
        check_alignment(source,grid)
        if source.descriptions.count('lst_c')!=1:
            raise ValueError('Exactly one named lst_c band required; no inferred band order')
        band=source.descriptions.index('lst_c')+1
        if source.dtypes[band-1]!='float32' or source.nodatavals[band-1]!=-9999:
            raise ValueError('Expected Float32 LST with nodata=-9999')
        embedded=source.units[band-1] or source.tags(band).get('units')
        if embedded and embedded not in ('degC','celsius','Celsius'):
            raise ValueError(f'Conflicting embedded LST units: {embedded}')
        count=0; lo=float('inf'); hi=-float('inf')
        for window in windows(source.height,source.width):
            values=source.read(band,window=window)
            valid=(source.read_masks(band,window=window)>0)&(values!=-9999)&np.isfinite(values)
            count+=int(valid.sum())
            if valid.any(): lo=min(lo,float(values[valid].min())); hi=max(hi,float(values[valid].max()))
        if count and (lo<=-273.15 or hi>=150):
            raise ValueError(f'LST values inconsistent with declared terrestrial Celsius; inspect units: {lo}, {hi}')
        return dict(path=str(Path(path).resolve()),sha256=fingerprint(path),lst_band=band,
                    descriptions=list(source.descriptions),crs=str(source.crs),ee_affine=list(source.transform)[:6],
                    gdal_geotransform=list(source.transform.to_gdal()),width=source.width,height=source.height,
                    bounds=list(source.bounds),nodata=source.nodatavals[band-1],dtype=source.dtypes[band-1],
                    units=units,embedded_units=embedded,mask_flags=[f.name for f in source.mask_flag_enums[band-1]],
                    valid_pixels_full_domain=count,min_c=lo if count else None,max_c=hi if count else None)


def download_temperature(row,path,grid,root,manifest_sha):
    import ee
    import certifi
    os.environ.setdefault('SSL_CERT_FILE',certifi.where())
    project=json.loads((Path(root)/'config/earthengine.json').read_text())['project']
    ee.Initialize(project=project)
    image=ee.Image(row['asset_uri'])
    info=image.getInfo()
    bands=info['bands']; names=[b['id'] for b in bands]
    declared=row['band_order'].split(',')
    if names!=declared or names.count('lst_c')!=1:
        raise ValueError('Actual EE band identities/order disagree with manifest')
    for band in bands:
        if (band['crs']!=grid.crs or band['crs_transform']!=list(grid.affine)[:6]
                or band['dimensions']!=[grid.width,grid.height]):
            raise ValueError(f'Incompatible EE grid: {band}')
    lst=image.select('lst_c')
    if bands[names.index('lst_c')]['data_type']['precision']!='float':
        raise ValueError('Expected Float32 EE lst_c')
    units=row['units'].split(',')[declared.index('lst_c')]
    if units!='degC': raise ValueError('Manifest lst_c unit must be degC')
    if info.get('properties',{}).get('units',row['units'])!=row['units']:
        raise ValueError('Conflicting embedded asset units')
    packed=lst.unmask(-9999,False).addBands(lst.mask().gt(0).unmask(0,False).rename('lst_mask'))
    path=Path(path); sidecar=path.with_suffix('.source.json')
    if path.exists() or sidecar.exists(): raise FileExistsError(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.thermal-download-',dir=path.parent) as temporary:
        candidate=Path(temporary)/path.name
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
            with rasterio.open(candidate,'w',driver='GTiff',width=grid.width,height=grid.height,count=1,
                               crs=grid.crs,transform=grid.affine,dtype='float32',nodata=-9999,compress='deflate',tiled=True) as output:
                for row_start in range(0,grid.height,200):
                    height=min(200,grid.height-row_start)
                    values=download_tile(packed,dict(crs=grid.crs,transform=list(grid.affine)[:6],width=grid.width),
                                         row_start,height,-9999,'float',['lst_c','lst_mask'])
                    if not np.isin(values[1],[0,1]).all(): raise ValueError('Invalid transferred LST mask')
                    window=Window(0,row_start,grid.width,height)
                    output.write(values[0],1,window=window)
                    output.write_mask((values[1]*255).astype('uint8'),window=window)
                output.set_band_description(1,'lst_c'); output.set_band_unit(1,'degC')
                output.update_tags(source_asset=row['asset_uri'],source_year=row['year'],source_version=row['version'])
        inspected=inspect_temperature(candidate,grid,units)
        provenance=dict(downloaded_at_utc=datetime.now(timezone.utc).isoformat(),manifest_sha256=manifest_sha,
                        manifest_row=row,ee_metadata=info,sha256=inspected['sha256'],
                        selected_band='lst_c',transport='native exact grid, original Float32 Celsius values plus independent EE mask>0',
                        units_evidence='Manifest degC and named lst_c; Navya derivation subtracts 273.15 once; real ranges corroborate producer records. EE unit properties may be absent.',
                        season='January 1 inclusive to May 1 exclusive (Navya published workflow)',
                        provenance_limit='Producing commit is manifest declaration; asset execution/season properties absent. No Dayal lst_k substitution.')
        candidate.replace(path); sidecar.write_text(json.dumps(provenance,indent=2)+'\n')


def resolve_temperatures(root,data_dir,grid,version,download=False):
    manifest=Path(root)/'manifests/navya.csv'; manifest_sha=fingerprint(manifest)
    selected=[r for r in records(manifest) if (r['product'],r['scope'],r['version'])==('env','final',version)]
    if len(selected)!=5 or {int(r['year']) for r in selected}!=set(YEARS):
        raise ValueError('Select exactly five explicit final Navya product versions')
    sources={}; audit=[]
    for row in sorted(selected,key=lambda r:int(r['year'])):
        if row['grid_id']!=grid.source_grid_id or row['crs']!=grid.crs or row['nodata']!='-9999' or 'failed' in row['status']:
            raise ValueError('Manifest declares incompatible/rejected thermal product')
        names=row['band_order'].split(','); units=row['units'].split(',')
        if names.count('lst_c')!=1 or len(names)!=len(units): raise ValueError('No unambiguous LST/units mapping')
        unit=units[names.index('lst_c')]
        path=next((p for p in local_candidates(row,data_dir) if p.is_file()),None)
        provenance=None
        if path is None:
            path=Path(data_dir)/'consumers/pulkit/thermal'/version/f"env_{row['year']}_lst_c.tif"
            if not path.exists():
                if not download: raise FileNotFoundError(f'{row["year"]}: missing {row["asset_uri"]} consumer copy; use --download-ee')
                download_temperature(row,path,grid,root,manifest_sha)
            provenance=json.loads(path.with_suffix('.source.json').read_text())
            if provenance['manifest_row']!=row or provenance['manifest_sha256']!=manifest_sha or provenance['sha256']!=fingerprint(path):
                raise ValueError('Thermal consumer source/provenance changed')
        metadata=inspect_temperature(path,grid,unit)
        sources[int(row['year'])]=path
        audit.append(dict(year=int(row['year']),manifest_row=row,manifest_sha256=manifest_sha,
                          local=metadata,provenance=provenance,status='verified'))
        print(f"Verified Navya {row['year']}: {path}",flush=True)
    return sources,audit


def main():
    import argparse
    from .grid import ROOT,load_contract
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-dir',type=Path,default=Path(os.getenv('GIS_DATA_DIR',ROOT/'GIS_DATA_DIR')))
    p.add_argument('--version',required=True); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--download-ee',action='store_true'); args=p.parse_args()
    if args.output.exists(): raise FileExistsError(args.output)
    grid,_,_=load_contract()
    _,audit=resolve_temperatures(ROOT,args.data_dir,grid,args.version,args.download_ee)
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(audit,indent=2)+'\n')


if __name__=='__main__': main()
