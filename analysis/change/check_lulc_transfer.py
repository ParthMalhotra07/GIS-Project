"""Compare consumer GeoTIFFs against fresh EE histograms and native-grid samples."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import rasterio

from .grid import ROOT, check_alignment, fingerprint, load_contract


def check(root, run_directory):
    import ee
    grid,_,config=load_contract(root)
    project=json.loads((Path(root)/'config/earthengine.json').read_text())['project']
    ee.Initialize(project=project)
    run=json.loads((Path(run_directory)/'run.json').read_text())
    region=ee.Geometry.Rectangle(config['bounds'],grid.crs,False)
    evidence=[]
    for year,reference in run['input_references'].items():
        if fingerprint(reference['path'])!=reference['sha256']:
            raise ValueError('Consumer TIFF changed since analysis')
        image=ee.Image(reference['manifest_row']['asset_uri'])
        info=image.getInfo()
        b,=info['bands']
        if b['crs']!=grid.crs or b['crs_transform']!=list(grid.affine)[:6] or b['dimensions']!=[grid.width,grid.height]:
            raise ValueError('EE grid changed since download')
        packed=image.unmask(0,False).addBands(image.mask().gt(0).unmask(0,False).rename('source_mask'))
        remote=packed.reduceRegion(ee.Reducer.frequencyHistogram().unweighted(),geometry=region,
            crs=grid.crs,crsTransform=list(grid.affine)[:6],maxPixels=1e8).getInfo()
        with rasterio.open(reference['path']) as source:
            check_alignment(source,grid)
            values=source.read(1); masks=(source.read_masks(1)>0).astype('uint8')
        local=dict(class_id={str(int(k)):int(v) for k,v in Counter(values.flat).items()},
                   source_mask={str(int(k)):int(v) for k,v in Counter(masks.flat).items()})
        normalized={band:{str(int(float(k))):int(v) for k,v in histogram.items()} for band,histogram in remote.items()}
        if normalized!=local:
            raise ValueError(f'{year}: source/consumer value or mask histogram mismatch')
        samples=[]; features=[]
        for value in np.unique(values):
            r,c=np.argwhere(values==value)[0]
            x=grid.affine.c+(int(c)+.5)*30; y=grid.affine.f-(int(r)+.5)*30
            samples.append(dict(row=int(r),col=int(c),class_id=int(value),source_mask=int(masks[r,c])))
            features.append(ee.Feature(ee.Geometry.Point([x,y],grid.crs),dict(row=int(r),col=int(c))))
        readback=packed.sampleRegions(collection=ee.FeatureCollection(features),properties=['row','col'],
            projection=ee.Projection(grid.crs,list(grid.affine)[:6]),geometries=False).getInfo()['features']
        observed={ (int(f['properties']['row']),int(f['properties']['col'])):
                   (int(f['properties']['class_id']),int(f['properties']['source_mask'])) for f in readback }
        if any(observed.get((s['row'],s['col']))!=(s['class_id'],s['source_mask']) for s in samples):
            raise ValueError(f'{year}: native-grid sample mismatch')
        evidence.append(dict(year=int(year),asset_uri=reference['manifest_row']['asset_uri'],
                             consumer_path=reference['path'],sha256=reference['sha256'],
                             histogram_full_domain=local,source_mask_and_values_histograms_match=True,
                             native_grid_samples_match=True,samples=samples,ee_metadata=info))
    return dict(passed=True,evidence_kind='Fresh read-only EE/native-grid sample and complete-domain histogram comparison with local consumer copies',
                run_id=run['run_id'],source_run_sha256=fingerprint(Path(run_directory)/'run.json'),
                year_checks=evidence,interpretation='Data transfer checks only; not independent classification accuracy or source-season validation')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists(): raise FileExistsError(args.output)
    evidence=check(args.root,args.run)
    args.output.write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps(dict(passed=evidence['passed'],years=len(evidence['year_checks']))))


if __name__=='__main__': main()
