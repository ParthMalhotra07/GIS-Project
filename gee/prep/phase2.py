"""Read-only consumer smoke checks and paired preprocessing evidence, not Navya/Pulkit's modules."""
import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from . import pilot

OUT = pilot.ROOT/'results/prep/phase2'


def run_for(year):
    return json.loads((OUT/str(year)/'run.json').read_text())


def derived_values(red, nir, kelvin):
    """Tiny smoke calculation only; missing thermal data does not mask optical."""
    denominator = red + nir if red is not None and nir is not None else None
    ndvi = (nir-red)/denominator if denominator not in (None,0) else None
    return {'smoke_ndvi':ndvi, 'smoke_lst_c':kelvin-273.15 if kelvin is not None else None}


def smoke_image(stack):
    red, nir = stack.select('red'), stack.select('nir')
    denominator = nir.add(red)
    # normalizedDifference masks negative inputs; arithmetic preserves QA-valid reflectance.
    ndvi = nir.subtract(red).divide(denominator).updateMask(denominator.neq(0)).rename('smoke_ndvi')
    return ndvi.addBands(stack.select('lst_k').subtract(273.15).rename('smoke_lst_c'))


def smoke(year, data_dir):
    import ee
    run=run_for(year)
    ee.Initialize(project=run['project'])
    g,_=pilot.contract()
    directory=Path(data_dir)/'pilot'/run['version']
    stack,qa=ee.Image(run['asset_ids']['stack']),ee.Image(run['asset_ids']['qa'])
    assert stack.bandNames().getInfo()==pilot.BANDS
    assert qa.bandNames().getInfo()==['n_opt','n_temp']
    derived=smoke_image(stack).addBands(qa).unmask(-9999,False)
    tr=Transformer.from_crs(4326,g['crs'],always_xy=True)
    rows=[]
    with rasterio.open(directory/f'stack_{year}.tif') as s, rasterio.open(directory/f'qa_{year}.tif') as q:
        for site in csv.DictReader((pilot.ROOT/'config/pilot_samples.csv').open()):
            lon,lat=float(site['lon']),float(site['lat'])
            row,col=s.index(*tr.transform(lon,lat))
            pixel=s.read(masked=True,window=((row,row+1),(col,col+1)))[:,0,0]
            vals=[None if np.ma.is_masked(x) else float(x) for x in pixel]
            local=derived_values(vals[2],vals[3],vals[6])
            remote=derived.reduceRegion(ee.Reducer.first(),ee.Geometry.Point([lon,lat]),
                crs=g['crs'],crsTransform=g['pilot_grid']['transform'],maxPixels=100).getInfo()
            for name,expected in local.items():
                actual=remote[name]
                assert actual==-9999 if expected is None else np.isclose(actual,expected,atol=1e-6,rtol=1e-6), (site,name,actual,expected)
            counts=q.read(window=((row,row+1),(col,col+1)))[:,0,0]
            assert counts[0]==remote['n_opt'] and counts[1]==remote['n_temp']
            rows.append(dict(site_id=site['site_id'],candidate_kind=site['kind'],lon=lon,lat=lat,
                             local=local,earth_engine=remote))
    result=dict(year=year,checked_utc=datetime.now(timezone.utc).isoformat(),
        credential_context='Dayal cached local EE OAuth; NOT Navya credentials',
        navya_code='Not available in this checkout; this is a Dayal read-only smoke check',
        asset_ids=run['asset_ids'],samples=rows,local_remote_match=True,
        exported_environmental_outputs=False,navya_access='pending',navya_acceptance='pending')
    pilot.save(OUT/str(year)/'consumer_smoke.json',result)
    print(f'{year} real consumer smoke passed under Dayal credentials')
    return result


def merge_records(path, rows, keys):
    """Upsert supplied keys; retain all unrelated rows and extra columns."""
    path=Path(path)
    old=[]
    if path.exists():
        with path.open() as f: old=list(csv.DictReader(f))
    fields=list(dict.fromkeys([k for r in old+rows for k in r]))
    for new in rows:
        key=tuple(str(new.get(k,'')) for k in keys)
        matches=[r for r in old if tuple(str(r.get(k,'')) for k in keys)==key]
        assert len(matches)<=1, f'Duplicate evidence key {key}'
        if matches: matches[0].update(new)
        else: old.append(dict(new))
    pilot.table(path,fields,old)


def compare(data_dir):
    g,a=pilot.contract();eligible=pilot.eligible_pixels(g,a)
    validations={};arrays={};counts={};stats=[];qa_stats={};quality={};samples=[];scenes=[];coverage=[]
    for year in [2015,2020]:
        run=run_for(year);directory=Path(data_dir)/'pilot'/run['version']
        val=pilot.validate_pair(directory,run['scene_count'],'real_reopened_geotiff',year=year)
        remote=json.loads((OUT/str(year)/'validation_real.json').read_text())
        assert remote['year']==year and all(v==0 for v in remote['ee_mask_qa_disagreements'].values())
        validations[str(year)]=val
        context=dict(year=year,scope='pilot',version=run['version'],producing_commit=run['producing_commit'])
        for name in ['scenes','samples','coverage']:
            with (OUT/str(year)/f'{name}.csv').open() as f: rows=list(csv.DictReader(f))
            for row in rows:
                row.update(context)
                if name=='scenes':
                    when=datetime.fromtimestamp(int(row['system:time_start'])/1000,timezone.utc)
                    start,end=pilot.season_for(year,g)
                    assert start<=when.date().isoformat()<end
                    assert row['PROCESSING_LEVEL']=='L2SP'
                    row['acquisition_utc']=when.isoformat()
            {'scenes':scenes,'samples':samples,'coverage':coverage}[name].extend(rows)
        assert sum(int(r['year'])==year for r in scenes)==run['scene_count']
        with rasterio.open(directory/f'stack_{year}.tif') as s, rasterio.open(directory/f'qa_{year}.tif') as q:
            arrays[year]=s.read_masks()>0;counts[year]=q.read()
            qa_stats[str(year)]={}
            for i,name in enumerate(q.descriptions):
                values,n=np.unique(counts[year][i],return_counts=True)
                qa_stats[str(year)][name]={str(x):int(c) for x,c in zip(values,n)}
            quality[str(year)]={'n_temp_greater_than_n_opt_pixels':int((counts[year][1]>counts[year][0]).sum()),
                'n_opt_greater_than_n_temp_pixels':int((counts[year][0]>counts[year][1]).sum()),'reflectance_flags':{}}
            for i,band in enumerate(pilot.BANDS):
                values=s.read(i+1,masked=True).compressed()
                if i<6:
                    quality[str(year)]['reflectance_flags'][band]={'negative_pixels':int((values<0).sum()),
                        'above_one_pixels':int((values>1).sum()),'policy':'Screening flags only; QA-valid scaled values preserved'}
                percentiles=np.percentile(values,[0,2,50,98,100])
                stats.append(dict(year=year,band=band,valid_pixels=len(values),
                    minimum=float(percentiles[0]),p02=float(percentiles[1]),median=float(percentiles[2]),
                    p98=float(percentiles[3]),maximum=float(percentiles[4])))
    for product in ['stack','qa']:
        for key in ['crs','transform','bounds','width','height','nodata','dtypes','descriptions']:
            assert validations['2015'][product][key]==validations['2020'][product][key], (product,key)
    paired=[]
    for i,band in enumerate(pilot.BANDS):
        both=arrays[2015][i]&arrays[2020][i]&eligible
        paired.append(dict(band=band,eligible_pixels=int(eligible.sum()),
            valid_2015=int((arrays[2015][i]&eligible).sum()),valid_2020=int((arrays[2020][i]&eligible).sum()),
            paired_valid_pixels=int(both.sum()),paired_valid_fraction=float(both.sum()/eligible.sum())))
    pilot.table(OUT/'paired_coverage.csv',list(paired[0]),paired)
    pilot.table(OUT/'band_distributions.csv',list(stats[0]),stats)
    pilot.save(OUT/'qa_histograms.json',qa_stats)
    pilot.save(OUT/'quality_flags.json',quality)
    # Migrate legacy records with provenance known from the Phase 1 run, never guess a new output.
    legacy=json.loads((pilot.ROOT/'results/prep/run.json').read_text())
    for name,incoming,keys in [('scenes',scenes,['year','scope','version','LANDSAT_PRODUCT_ID']),
                              ('coverage',coverage,['year','scope','version','product','band']),
                              ('samples',samples,['year','scope','version','site_id','band'])]:
        path=pilot.ROOT/'results/prep'/f'{name}.csv'
        with path.open() as f: old=list(csv.DictReader(f))
        for row in old:
            if 'year' not in row:row.update(year=2020,scope='pilot',version=legacy['version'],producing_commit=legacy['producing_commit'])
        if old:pilot.table(path,list(old[0]),old)
        merge_records(path,incoming,keys)
    result=dict(checked_utc=datetime.now(timezone.utc).isoformat(),credential_context='Dayal credentials',
                exact_grid_match=True,season_by_year={str(y):pilot.season_for(y,g) for y in [2015,2020]},
                source_scene_counts={str(y):run_for(y)['scene_count'] for y in [2015,2020]},
                paired_coverage=paired,consumer_access='pending',consumer_acceptance='pending',
                source_versions={str(y):run_for(y)['version'] for y in [2015,2020]})
    pilot.save(OUT/'comparison.json',result)
    print('Both real pilots match spatial and seasonal contracts; paired coverage recorded')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['smoke','compare'])
    p.add_argument('--year',type=int,choices=[2015,2020],default=2020)
    p.add_argument('--data-dir',default=str(pilot.ROOT/'GIS_DATA_DIR'))
    args=p.parse_args()
    if args.action=='smoke':smoke(args.year,args.data_dir)
    else:compare(args.data_dir)


if __name__=='__main__':main()
