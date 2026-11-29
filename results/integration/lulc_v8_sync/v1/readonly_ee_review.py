import os,sys,json,csv,subprocess,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
root=Path(os.environ['TASK_LULC_DIR']);sys.path.insert(0,str(root))
import ee
from gee.lulc import contracts,verify_release as verify
out=root/'results/integration/lulc_v8_sync/v1';out.mkdir(parents=True,exist_ok=True)
ee.Initialize(project=json.loads((root/'config/earthengine.json').read_text())['project']);ee.data.setDeadline(120000);ee.data.setMaxRetries(0)
shared=contracts.load_shared_contract(root);grid,aoi_doc,projection,aoi,inside,region=verify._projection_and_aoi(shared,ee)
manifest=list(csv.DictReader((root/'results/lulc/release/lulc_v8/manifest.csv').open()));samples=json.loads((root/'results/lulc/release/lulc_v8/expected_samples.json').read_text())
producer=list(csv.DictReader((root/'manifests/dayal_shared_contract_v2.csv').open()));qa={(int(r['year']),r['variant']):r for r in producer if r['product']=='qa'}
def check(row):
 record=verify._validate_asset(ee,row,samples,grid,projection,aoi,inside,region)
 q=ee.Image(qa[(int(row['year']),row['variant'])]['asset_uri']).select('n_opt').gt(0).unmask(0,False)
 image=ee.Image(row['asset_uri']);valid=image.mask().gt(0).And(image.gt(0)).unmask(0,False)
 delta=valid.neq(q).And(inside).reduceRegion(ee.Reducer.sum().unweighted(),region,crs=grid['crs'],crsTransform=grid['transform'],maxPixels=2000000).getInfo()['class_id']
 if delta!=0: raise ValueError(f"LULC/shared optical mask mismatch: {row['year']}/{row['variant']}: {delta}")
 record.update(year=int(row['year']),variant=row['variant'],shared_qa_asset=qa[(int(row['year']),row['variant'])]['asset_uri'],shared_optical_mask_disagreements=delta)
 path=out/f"ee_{row['year']}_{row['variant']}.json";path.write_text(json.dumps(record,indent=2)+'\n')
 print('Reopened v8',row['year'],row['variant'],'valid',record['valid_pixel_count'],'mask mismatches',delta,flush=True);return record
records=[]
with ThreadPoolExecutor(max_workers=2) as pool:
 for f in as_completed([pool.submit(check,row) for row in manifest]): records.append(f.result())
result=dict(status='passed',is_fixture=False,reviewed_lulc_tip='f37ebccf68d6bf8f18f3678709f7fd384875a6be',sync_main='40d1eb94aa1ccfec93dcee13e85c81278ab0468c',review_code_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),source_producing_commit='4c0674800e4419725ca8f819c0e81505954f8ff3',assets_reopened=7,all_shared_optical_masks_match=True,independent_accuracy='blocked_not_evaluated_spectral_labels_only',scientific_anomalies_corrected=False,drive_copies='Not reopened by this review; original release verification is preserved separately',assets=sorted(records,key=lambda r:(r['year'],r['variant'])))
(out/'ee_review.json').write_text(json.dumps(result,indent=2)+'\n')
