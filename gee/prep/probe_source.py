"""Cross-check actual first-scene DN scaling at declared review sites."""
import argparse
from pathlib import Path
import numpy as np
import ee
from .pilot import (contract, select_collection, mask_observation, scale_observation,
                    SR, OPT, RESULTS, save)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--year',type=int,choices=[2015,2020],default=2020)
    p.add_argument('--results-dir',type=Path,default=RESULTS)
    args=p.parse_args()
    ee.Initialize(project='gis-landcover-bengaluru-515517')
    g,a=contract()
    source=ee.Image(select_collection(ee,ee.Geometry(a['features'][0]['geometry'],None,False),g,args.year).first())
    probe=source.select(SR+['ST_B10','QA_PIXEL','QA_RADSAT']).addBands(
        scale_observation(mask_observation(source,ee),ee))
    rows=[]
    product=source.get('LANDSAT_PRODUCT_ID').getInfo()
    for site,xy in [('AC002',[77.668,12.838]),('AC023',[77.64108,12.92246])]:
        values=probe.reduceRegion(ee.Reducer.first(),ee.Geometry.Point(xy),
            crs=g['crs'],crsTransform=g['pilot_grid']['transform'],maxPixels=100).getInfo()
        clear=(int(values['QA_PIXEL'])&63)==0 and values['QA_RADSAT']==0
        checks={}
        if clear:
            for raw,name in zip(SR,OPT):
                if values.get(name) is not None:
                    checks[name]=bool(np.isclose(values[name],values[raw]*0.0000275-0.2,rtol=0,atol=1e-10))
            if values.get('lst_k') is not None:
                checks['lst_k']=bool(np.isclose(values['lst_k'],values['ST_B10']*0.00341802+149,rtol=0,atol=1e-10))
        assert checks and all(checks.values()), 'No supported scaling proof or a mismatch at this site'
        rows.append(dict(site=site,lon=xy[0],lat=xy[1],source_product=product,
            values=values,clear=clear,water_bit=bool(int(values['QA_PIXEL'])&128),scaling_checks=checks))
    save(args.results_dir/'source_sample.json',rows)
    print('Real source scaling checks passed:',product)


if __name__=='__main__':main()
