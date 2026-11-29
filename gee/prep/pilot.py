"""Reproducible 2015/2020 pilot runner. No authentication or export occurs on import."""
import argparse
import csv
import json
import os
import re
import hashlib
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone

import numpy as np
import rasterio
from affine import Affine
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / 'results/prep'
SR = ['SR_B2', 'SR_B3', 'SR_B4', 'SR_B5', 'SR_B6', 'SR_B7']
OPT = ['blue', 'green', 'red', 'nir', 'swir1', 'swir2']
BANDS = OPT + ['lst_k']
UNITS = ['reflectance'] * 6 + ['kelvin']
SCENE_FIELDS = ['system:index', 'system:time_start', 'LANDSAT_PRODUCT_ID',
                'SPACECRAFT_ID', 'WRS_PATH', 'WRS_ROW', 'CLOUD_COVER', 'PROCESSING_LEVEL']


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + '\n')


def table(path, fields, rows):
    with Path(path).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def contract():
    # Historical v1/v2 pilot reproduction stays on its original Jan–Mar contract.
    # New source releases use gee.prep.shared_contract and gee.prep.release.
    grid = json.loads(Path(__file__).with_name('legacy_grid_v1.json').read_text())
    aoi = json.loads((ROOT / 'config/aoi.geojson').read_text())
    p = grid['pilot_grid']
    t = grid['transform']
    assert grid['crs'] == 'EPSG:32643' and t[:2] == [30, 0] and t[3:5] == [0, -30]
    assert p['transform'] == [30, 0, t[2]+30*p['col_offset'], 0, -30, t[5]-30*p['row_offset']]
    assert p['col_offset'] >= 0 and p['row_offset'] >= 0
    assert p['width'] > 0 and p['height'] > 0
    assert p['col_offset'] + p['width'] <= grid['width']
    assert p['row_offset'] + p['height'] <= grid['height']
    for w in [grid, grid['full_grid'], p]:
        tr = w['transform']
        assert w['bounds'] == [tr[2], tr[5]-30*w['height'], tr[2]+30*w['width'], tr[5]]
    assert grid['season']['start_inclusive'] == '2020-01-01'
    assert grid['season']['end_exclusive'] == '2020-04-01'
    assert aoi['features'][0]['properties']['aoi_version'] == grid['aoi_version']
    return grid, aoi


def assert_nonempty(count):
    if not count:
        raise ValueError('EMPTY_COLLECTION: no L2SP scenes in AOI/date window')
    if count > 65535:
        raise ValueError('QA UInt16 count overflow')


def season_for(year, grid):
    if year not in (2015, 2020):
        raise ValueError('Only matching 2015/2020 pilots are authorized')
    season = grid['season']
    return (f"{year}-{season['start_inclusive'][5:]}",
            f"{year}-{season['end_exclusive'][5:]}")


def select_collection(ee, aoi, grid, year=2020):
    start, end = season_for(year, grid)
    return (ee.ImageCollection('LANDSAT/LC08/C02/T1_L2').filterBounds(aoi)
            .filterDate(start, end)
            .filter(ee.Filter.eq('PROCESSING_LEVEL', 'L2SP')).sort('system:time_start'))


def export_region(ee, grid):
    # An inset < half a pixel preserves every intended pixel center while
    # avoiding an extra edge column from projected-region reprojection tolerance.
    west,south,east,north = grid['pilot_grid']['bounds']
    return ee.Geometry.Rectangle([west+1,south+1,east-1,north-1], grid['crs'], False)


def source_metadata(ee, source, count):
    return source.toList(count).map(lambda x: ee.Image(x).toDictionary(SCENE_FIELDS))


def mask_observation(img, ee, sr_bands=SR, thermal_band="ST_B10", excluded_bits=63):
    clear = img.select('QA_PIXEL').bitwiseAnd(excluded_bits).eq(0).And(img.select('QA_RADSAT').eq(0))
    sr = img.select(sr_bands)
    valid_opt = sr.mask().reduce(ee.Reducer.min()).And(
        sr.gt(0).reduce(ee.Reducer.min())).And(clear)
    temp = img.select(thermal_band)
    return ee.Image(sr.updateMask(valid_opt).addBands(temp.updateMask(clear.And(temp.gt(0))))
                    .copyProperties(img, SCENE_FIELDS[1:]))


def scale_observation(img, ee, sr_bands=SR, thermal_band="ST_B10"):
    return ee.Image(img.select(sr_bands).multiply(0.0000275).add(-0.2).rename(OPT)
            .addBands(img.select(thermal_band).multiply(0.00341802).add(149).rename('lst_k'))
            .copyProperties(img, SCENE_FIELDS[1:]))


def composite(ee, source, aoi):
    prepared = source.map(lambda img: scale_observation(mask_observation(img, ee), ee))
    return {
        'stack': prepared.median().select(BANDS).float().clip(aoi),
        'qa': prepared.select(['blue', 'lst_k']).count().rename(['n_opt', 'n_temp'])
            .unmask(0, False).uint16().clip(aoi),
    }


def metadata(ds):
    return dict(crs=str(ds.crs), transform=list(ds.transform)[:6],
                bounds=list(ds.bounds), width=ds.width, height=ds.height,
                nodata=ds.nodata, dtypes=list(ds.dtypes), descriptions=list(ds.descriptions))


def check_grid(meta, grid, window):
    assert meta['crs'] == grid['crs'], f"CRS: {meta['crs']}"
    for key in ['transform', 'bounds']:
        assert np.allclose(meta[key], window[key], rtol=0, atol=1e-7), f'{key}: {meta[key]}'
    for key in ['width', 'height']:
        assert meta[key] == window[key], f'{key}: {meta[key]}'


def eligible_pixels(grid, aoi):
    p = grid['pilot_grid']
    geom = transform_geom('EPSG:4326', grid['crs'], aoi['features'][0]['geometry'])
    return geometry_mask([geom], (p['height'], p['width']), Affine(*p['transform']),
                         invert=True, all_touched=False)


def validate_pair(directory, scene_count, evidence_kind="unclassified_reopened_geotiff", year=2020):
    """Reopen TIFFs and validate every band against independent QA counts."""
    grid, aoi = contract()
    eligible = eligible_pixels(grid, aoi)
    assert eligible.any(), 'No eligible AOI pixel centers'
    directory = Path(directory)
    with rasterio.open(directory / f'stack_{year}.tif') as s, rasterio.open(directory / f'qa_{year}.tif') as q:
        sm, qm = metadata(s), metadata(q)
        for m in (sm, qm):
            check_grid(m, grid, grid['pilot_grid'])
        assert s.count == 7 and q.count == 2
        assert list(s.descriptions) == BANDS and list(q.descriptions) == ['n_opt', 'n_temp']
        assert s.nodata == -9999 and all(t == 'float32' for t in s.dtypes)
        assert all(t == 'uint16' for t in q.dtypes)
        assert q.nodata is None, 'QA zero is a meaningful count, not nodata'
        for i,unit in enumerate(UNITS,1):
            assert s.tags(i).get('units') == unit, f'Missing/wrong band unit {i}'
        for i in (1,2):
            assert q.tags(i).get('units') == 'observations', f'Missing/wrong QA unit {i}'
        raw, masks, qa = s.read(), s.read_masks() > 0, q.read()
        assert np.array_equal(masks, raw != -9999), 'Per-band nodata masks disagree'
        assert np.isfinite(raw[masks]).all(), 'Nonfinite real observations'
        assert all(masks[i].any() for i in range(7)), 'Pilot has an entirely missing band'
        assert (qa <= scene_count).all()
        assert (qa[:, ~eligible] == 0).all()
        for i in range(7):
            expected = (qa[0 if i < 6 else 1] > 0) & eligible
            assert np.array_equal(masks[i], expected), f'QA/mask disagreement: {BANDS[i]}'
        assert np.all((raw[6][masks[6]] >= 149) & (raw[6][masks[6]] <= 373.0))
        rows = [dict(product='stack', band=b, eligible_pixels=int(eligible.sum()),
                     valid_pixels=int((masks[i] & eligible).sum()),
                     valid_fraction=float((masks[i] & eligible).sum() / eligible.sum()),
                     evidence=evidence_kind) for i, b in enumerate(BANDS)]
        rows += [dict(product='qa', band=b, eligible_pixels=int(eligible.sum()),
                      valid_pixels=int(((qa[i] > 0) & eligible).sum()),
                      valid_fraction=float(((qa[i] > 0) & eligible).sum() / eligible.sum()),
                      evidence=evidence_kind) for i, b in enumerate(['n_opt','n_temp'])]
        return dict(stack=sm, qa=qm, coverage=rows,
                    aggregate_valid_fraction=float((masks.all(axis=0) & eligible).sum() / eligible.sum()))


def preflight(ee, project, asset_root, team_reader):
    record = {'checked_utc': datetime.now(timezone.utc).isoformat(), 'project': project,
              'asset_root': asset_root, 'status': 'blocked', 'shared_access_verified': False}
    try:
        ee.Initialize(project=project)
        record['tasks'] = [t.status() for t in ee.batch.Task.list()]
        record['asset_roots'] = ee.data.getAssetRoots()
        if not asset_root:
            raise ValueError('Missing verified team asset root; supply --asset-root')
        record['root_metadata'] = (ee.data.listAssets({'parent': asset_root})
                                   if asset_root.endswith('/assets') else ee.data.getAsset(asset_root))
        # /assets is a virtual collection, not an asset with an asset-level ACL.
        # Project IAM may grant inherited access that an empty folder ACL omits.
        # Allow independent export, but never infer teammate access from our own.
        if not asset_root.endswith('/assets'):
            record['root_acl'] = ee.data.getAssetAcl(asset_root)
            acl = record['root_acl']
            principals = acl.get('readers', []) + acl.get('writers', []) + acl.get('owners', [])
            record['shared_access_verified'] = bool(team_reader and team_reader in principals)
        else:
            record['root_acl_status'] = 'virtual root; inherited project IAM requires separate evidence'
        if not record['shared_access_verified']:
            record['access_limitation'] = 'Producer export/validation may proceed; consumer access still requires observed output read access or a real consumer check'
        record['status'] = 'accessible'
    except Exception as exc:
        record['error'] = str(exc)
    save(RESULTS / 'access.json', record)
    return record


def ids_for(root, version, year=2020):
    season_for(year, contract()[0])
    if not re.fullmatch(r'[A-Za-z0-9_-]+',version):
        raise ValueError('Version must be a single alphanumeric/underscore/hyphen component')
    if not root or '/assets' not in root:
        raise ValueError('An observed Earth Engine asset root is required')
    return {p: f'{root.rstrip("/")}/pilot/{version}/{p}_{year}' for p in ['stack', 'qa']}


def raster_checksums(directory, year):
    directory = Path(directory)
    return {f'{product}_{year}.tif': hashlib.sha256(
        (directory/f'{product}_{year}.tif').read_bytes()).hexdigest()
        for product in ['stack','qa']}


def clean_commit():
    if subprocess.check_output(['git','status','--porcelain'], cwd=ROOT).strip():
        raise RuntimeError('Commit all producing code/config before export; working tree is dirty')
    return subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip()


def submit(ee, args):
    # Preflight writes evidence; capture producing commit before that mutation.
    commit = clean_commit()
    access = preflight(ee, args.project, args.asset_root, args.team_reader)
    if access['status'] != 'accessible':
        raise RuntimeError(access.get('error'))
    if (RESULTS / 'run.json').exists():
        raise RuntimeError('A run record exists; monitor/verify it before starting another version')
    grid, geojson = contract()
    p = grid['pilot_grid']
    aoi = ee.Geometry(geojson['features'][0]['geometry'], None, False)
    region = export_region(ee, grid)
    year = args.year
    start, end = season_for(year, grid)
    source = select_collection(ee, aoi, grid, year)
    count = source.size().getInfo()
    assert_nonempty(count)
    # Preserve metadata from collection images themselves: Image.id() can be a
    # short scene index, which must never be reloaded as a global asset ID.
    scenes = source_metadata(ee, source, count).getInfo()
    table(RESULTS / 'scenes.csv', SCENE_FIELDS, scenes)
    ids = ids_for(args.asset_root, args.version, year)
    tasks = access['tasks']
    images = composite(ee, source, aoi)
    run = dict(year=year, start_inclusive=start, end_exclusive=end, producing_commit=commit, project=args.project, asset_root=args.asset_root,
               version=args.version, grid_id=p['grid_id'], scene_count=count, asset_ids=ids, tasks={},
               export_region_edge_inset_m=1, expected_transform=p['transform'],
               expected_dimensions=[p['width'],p['height']])
    # Create only missing folders after successful root read and ACL check.
    for folder in [f'{args.asset_root}/pilot', f'{args.asset_root}/pilot/{args.version}']:
        children = ee.data.listAssets({'parent': folder.rsplit('/',1)[0]}).get('assets', [])
        if not any(x['name'] == folder for x in children):
            ee.data.createAsset({'type':'FOLDER'}, folder)
    for product in ['stack','qa']:
        parent = ids[product].rsplit('/',1)[0]
        children = ee.data.listAssets({'parent':parent}).get('assets', [])
        if any(x['name'] == ids[product] for x in children):
            raise RuntimeError(f'Output exists, verify it instead: {ids[product]}')
        description = f'dayal_{args.version}_{product}_{year}_asset'
        matches = [x for x in tasks if x.get('description') == description]
        if matches:
            raise RuntimeError(f'Matching task already exists; inspect rather than duplicate: {matches}')
    for product in ['stack','qa']:
        image = images[product].set(dict(producing_commit=commit, grid_id=p['grid_id'],
            year=year, scope='pilot', version=args.version, source_scene_count=count,
            start_inclusive=start, end_exclusive=end,
            band_order_json=json.dumps(BANDS if product == 'stack' else ['n_opt','n_temp']),
            band_units_json=json.dumps(UNITS if product == 'stack' else ['observations','observations']),
            export_region_edge_inset_m=1))
        task = ee.batch.Export.image.toAsset(image=image,
            description=f'dayal_{args.version}_{product}_{year}_asset', assetId=ids[product],
            region=region, crs=grid['crs'], crsTransform=p['transform'],
            pyramidingPolicy={'.default':'sample'}, maxPixels=10_000_000)
        task.start()
        run['tasks'][product] = task.id
        save(RESULTS / 'run.json', run)  # Persist each submission immediately.
    print('Submitted; run monitor then verify. Manifest remains pending.')


def monitor(ee, args):
    ee.Initialize(project=args.project)
    run = json.loads((RESULTS / 'run.json').read_text())
    while True:
        statuses = ee.data.getTaskStatus(list(run['tasks'].values()))
        save(RESULTS / 'tasks.json', statuses)
        print([(s['id'],s['state']) for s in statuses], flush=True)
        if any(s['state'] in ['FAILED','CANCELLED'] for s in statuses):
            raise RuntimeError('Export failed/cancelled; inspect results/prep/tasks.json')
        if all(s['state'] == 'COMPLETED' for s in statuses):
            return
        time.sleep(30)


def qa_validity_difference(stack, qa):
    # EE mask weights can be fractional; validity is strictly mask > 0.
    # Compare validity to counts without equating positive opacity to nodata.
    expected = qa.select(['n_opt']*6+['n_temp'], BANDS).gt(0)
    return stack.mask().gt(0).unmask(0,False).neq(expected.unmask(0,False))


def verify(ee, args):
    """Download reopened assets on exact pilot grid, compare pixel/mask/count data."""
    import io
    import urllib.request
    import zipfile
    ee.Initialize(project=args.project)
    run = json.loads((RESULTS / 'run.json').read_text())
    assert args.project == run['project'], 'Use the producing project'
    year = run.get('year', 2020)
    assert year == getattr(args, 'year', 2020), 'Run record/year mismatch'
    grid, aoi = contract()
    p = grid['pilot_grid']
    directory = Path(args.data_dir) / 'pilot' / run['version']
    directory.mkdir(parents=True, exist_ok=True)
    reopened = {}
    for product, asset_id in run['asset_ids'].items():
        image = ee.Image(asset_id)
        info = image.getInfo()  # Reopen, never trust task status alone.
        assert info['properties']['producing_commit'] == run['producing_commit']
        assert info['properties']['year'] == year
        assert info['properties']['version'] == run['version']
        assert (info['properties']['start_inclusive'],info['properties']['end_exclusive']) == season_for(year,grid)
        assert info['properties']['source_scene_count'] == run['scene_count']
        names = BANDS if product == 'stack' else ['n_opt','n_temp']
        assert [b['id'] for b in info['bands']] == names
        assert info['properties']['grid_id'] == p['grid_id']
        assert json.loads(info['properties']['band_order_json']) == names
        assert json.loads(info['properties']['band_units_json']) == (UNITS if product == 'stack' else ['observations','observations'])
        for band in info['bands']:
            assert band['crs'] == grid['crs']
            assert np.allclose(band['crs_transform'], p['transform'],rtol=0,atol=1e-7)
            assert band['dimensions'] == [p['width'],p['height']]
        acl = ee.data.getAssetAcl(asset_id)
        principals = acl.get('readers', []) + acl.get('writers', []) + acl.get('owners', [])
        reopened[product] = dict(metadata=info, acl=acl,
            teammate_read_supported=bool(args.team_reader and args.team_reader in principals))
        # Explicitly reject valid sentinel values in EE; original masks are retained.
        bad = image.eq(-9999).reduceRegion(ee.Reducer.sum(),
            ee.Geometry.Rectangle(p['bounds'],grid['crs'],False),
            crs=grid['crs'],crsTransform=p['transform'],maxPixels=1e7).getInfo()
        assert all(v in (0,None) for v in bad.values()), 'Sentinel exposed as valid EE data'
        download = image.unmask(-9999,False) if product == 'stack' else image.unmask(0,False)
        url = download.getDownloadURL(dict(crs=grid['crs'], crs_transform=p['transform'],
            dimensions=[p['width'],p['height']], format='ZIPPED_GEO_TIFF', filePerBand=False))
        with urllib.request.urlopen(url,timeout=120) as response:
            data = response.read()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries = [n for n in z.namelist() if n.endswith('.tif')]
            assert len(entries) == 1
            payload = z.read(entries[0])
        # Add local GeoTIFF nodata and ordered descriptions without altering values.
        with rasterio.MemoryFile(payload) as mem, mem.open() as src:
            profile = src.profile.copy()
            profile.update(nodata=-9999 if product == 'stack' else None)
            destination = directory/f'{product}_{year}.tif'
            if destination.exists():
                with rasterio.open(destination) as existing:
                    check_grid(metadata(existing), grid, p)
                    assert existing.dtypes == src.dtypes
                    assert np.array_equal(existing.read(), src.read()), 'Existing TIFF differs from asset; refusing overwrite'
                continue
            with rasterio.open(destination,'w',**profile) as dst:
                dst.write(src.read())
                for i,name in enumerate(names,1):
                    dst.set_band_description(i,name)
                    dst.update_tags(i,units=UNITS[i-1] if product=='stack' else 'observations')
    evidence = validate_pair(directory,run['scene_count'], evidence_kind='real_reopened_geotiff', year=year)
    # All-pixel local checks above are backed by exact-grid EE mask/count comparison.
    region = ee.Geometry.Rectangle(p['bounds'],grid['crs'],False)
    stack, qa = ee.Image(run['asset_ids']['stack']), ee.Image(run['asset_ids']['qa'])
    disagreements = qa_validity_difference(stack,qa).reduceRegion(
        ee.Reducer.sum().unweighted(),region,crs=grid['crs'],crsTransform=p['transform'],maxPixels=1e7).getInfo()
    mask_histograms = stack.mask().unmask(0,False).reduceRegion(
        ee.Reducer.frequencyHistogram().unweighted(),region,crs=grid['crs'],
        crsTransform=p['transform'],maxPixels=1e7).getInfo()
    assert all(v == 0 for v in disagreements.values()), disagreements
    samples = sample_locations(ee, directory, run, grid)
    table(RESULTS/'samples.csv', list(samples[0]), samples)
    evidence.update(year=year, credential_context='Dayal local EE OAuth; not Navya credentials',
                    verified_utc=datetime.now(timezone.utc).isoformat(), assets=reopened, samples=samples, ee_mask_qa_disagreements=disagreements,
                    ee_mask_histograms=mask_histograms,
                    producing_commit=run['producing_commit'],directory=str(directory.resolve()))
    table(RESULTS/'coverage.csv',list(evidence['coverage'][0]),evidence['coverage'])
    save(RESULTS/'validation_real.json',evidence)
    status = 'ready' if getattr(args,'producer_ready',False) else 'consumer_access_pending'
    write_delivery_manifest(run,evidence,status)
    save(RESULTS/'consumer_access.json',dict(year=year, producer_status=status,
        credential_context=evidence['credential_context'], navya_access='pending', navya_acceptance='pending',
        observed_output_acl_support=all(x['teammate_read_supported'] for x in reopened.values())))
    save(RESULTS/'checksums.json',raster_checksums(directory,year))
    # Promotion requires recorded representative points and observed teammate ACL.
    print(f'Reopened and validated {year}; producer status={status}; Navya access/acceptance pending.')
    return evidence


def sample_locations(ee, directory, run, grid):
    """Compare real EE and TIFF samples. Candidate landcover still needs review."""
    from pyproj import Transformer
    tr = Transformer.from_crs(4326, grid['crs'], always_xy=True)
    rows = []
    year = run.get('year',2020)
    with rasterio.open(directory/f'stack_{year}.tif') as stack, rasterio.open(directory/f'qa_{year}.tif') as qa:
        for site in csv.DictReader((ROOT/'config/pilot_samples.csv').open()):
            x,y = tr.transform(float(site['lon']),float(site['lat']))
            row,col = stack.index(x,y)
            assert 0 <= row < stack.height and 0 <= col < stack.width
            local = stack.read(window=((row,row+1),(col,col+1)))[:,0,0]
            counts = qa.read(window=((row,row+1),(col,col+1)))[:,0,0]
            point = ee.Geometry.Point([float(site['lon']),float(site['lat'])])
            remote = ee.Image(run['asset_ids']['stack']).unmask(-9999,False).addBands(
                ee.Image(run['asset_ids']['qa']).unmask(0,False)).reduceRegion(
                    ee.Reducer.first(),point,crs=grid['crs'],
                    crsTransform=grid['pilot_grid']['transform'],maxPixels=10).getInfo()
            for i,band in enumerate(BANDS):
                assert np.isclose(local[i],remote[band],rtol=1e-6,atol=1e-6)
                rows.append(dict(site_id=site['site_id'],kind=site['kind'],lon=site['lon'],
                    lat=site['lat'],row=row,col=col,band=band,units=UNITS[i],
                    value=None if local[i] == -9999 else float(local[i]),
                    valid=bool(local[i] != -9999),n_opt=int(counts[0]),n_temp=int(counts[1]),
                    interpretation_status=site['interpretation_status'],evidence='real_EE_and_TIFF'))
            assert counts[0] == remote['n_opt'] and counts[1] == remote['n_temp']
    return rows


def promote(ee, args):
    """Write ready rows only from reopened products and a supplied actual review."""
    if not args.site_review:
        raise ValueError('--site-review required; never infer human acceptance')
    review = json.loads(Path(args.site_review).read_text())
    assert review.get('accepted') is True and review.get('reviewer') and review.get('reviewed_utc')
    assert all(review.get(k) for k in ['roof','vegetation','water'])
    run = json.loads((RESULTS/'run.json').read_text())
    assert args.project == run['project'] and args.asset_root == run['asset_root']
    access = preflight(ee,args.project,args.asset_root,args.team_reader)
    assert access['status'] == 'accessible', access.get('error')
    verify(ee,args)  # Reopen again, never promote using stale JSON or fixtures.
    validation = json.loads((RESULTS/'validation_real.json').read_text())
    assert validation['samples'] and (RESULTS/'scenes.csv').exists()
    assert all(x['teammate_read_supported'] for x in validation['assets'].values()), (
        'Root ACL alone does not prove output access: share both real pilot assets with the recorded teammate')
    write_delivery_manifest(run,validation,'ready')
    save(RESULTS/'consumer_review.json',review)
    save(RESULTS/'checksums.json',raster_checksums(validation['directory'],run.get('year',2020)))


def write_delivery_manifest(run, validation, status):
    """Record real paths while preserving every unrelated/final manifest row."""
    assert status in ['ready', 'consumer_access_pending']
    year = run.get('year',2020)
    fields = (ROOT/'manifests/dayal.csv').read_text().splitlines()[0].split(',')
    with (ROOT/'manifests/dayal.csv').open() as f:
        records = list(csv.DictReader(f))
    g,_ = contract()
    for product in ['stack','qa']:
        key = (product,str(year),'pilot',run['version'])
        matching = [r for r in records if tuple(r[k] for k in ['product','year','scope','version']) == key]
        assert len(matching) <= 1, 'Duplicate manifest rows'
        record = matching[0] if matching else dict.fromkeys(fields,'')
        record.update(product=product,year=str(year),scope='pilot',version=run['version'],
            grid_id=g['pilot_grid']['grid_id'],crs=g['crs'],
            band_order=','.join(BANDS if product=='stack' else ['n_opt','n_temp']),
            units='reflectance (1-6); kelvin (7)' if product=='stack' else 'observations',
            nodata='-9999' if product=='stack' else 'none; zero=no observations',
            valid_fraction=validation['aggregate_valid_fraction'],asset_uri=run['asset_ids'][product],
            file_uri=(Path(validation['directory'])/f'{product}_{year}.tif').as_uri(),
            relative_path=f"pilot/{run['version']}/{product}_{year}.tif",commit=run['producing_commit'],status=status)
        if not matching: records.append(record)
    table(ROOT/'manifests/dayal.csv',fields,records)


def main():
    global RESULTS
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['preflight','code-editor','submit','monitor','verify','promote','inspect-parth'])
    p.add_argument('--project', default='gis-landcover-bengaluru-515517')
    p.add_argument('--asset-root',default=os.environ.get('EE_ASSET_ROOT'))
    p.add_argument('--team-reader',default=os.environ.get('EE_TEAM_READER'))
    p.add_argument('--version',default='v2')
    p.add_argument('--year',type=int,choices=[2015,2020],default=2020)
    p.add_argument('--results-dir',type=Path)
    p.add_argument('--producer-ready',action='store_true',help='Record validated producer readiness separately from consumer access')
    p.add_argument('--data-dir',default=os.environ.get('GIS_DATA_DIR',str(ROOT/'GIS_DATA_DIR')))
    p.add_argument('--output',default='/tmp/dayal_2020.js')
    p.add_argument('--parth-file')
    p.add_argument('--site-review',help='JSON file with reviewer, reviewed_utc, accepted=true, and comments for actual roof/vegetation/water samples')
    args = p.parse_args()
    if args.results_dir:
        RESULTS = args.results_dir.resolve()
    elif args.year == 2015:
        RESULTS = ROOT/'results/prep/phase2/2015'
    RESULTS.mkdir(parents=True,exist_ok=True)
    if args.asset_root:
        args.asset_root = args.asset_root.rstrip('/')
    if args.action == 'inspect-parth':
        if not args.parth_file: p.error('--parth-file required')
        with rasterio.open(args.parth_file) as ds:
            save(RESULTS/'parth_metadata.json',metadata(ds))
        return
    if args.action == 'code-editor':
        grid,aoi = contract()
        access = json.loads((RESULTS/'access.json').read_text())
        if access.get('status') != 'accessible' or access.get('asset_root') != args.asset_root:
            raise RuntimeError('Run successful preflight for this root before generating export tasks')
        payload = dict(year=args.year,grid=grid,aoi=aoi,version=args.version,
            assetIds=ids_for(args.asset_root,args.version,args.year),driveFolder=f'GIS_DAYAL_pilot_{args.version}',
            commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip())
        Path(args.output).write_text('var CONTRACT = '+json.dumps(payload)+';\n'+
                                    (ROOT/'gee/prep/build_stack.js').read_text())
        print(args.output)
        return
    import ee
    if args.action == 'preflight':
        result = preflight(ee,args.project,args.asset_root,args.team_reader)
        print(json.dumps(result,indent=2))
        if result['status'] != 'accessible': raise SystemExit(2)
    else:
        globals()[args.action](ee,args)


if __name__ == '__main__':
    main()
