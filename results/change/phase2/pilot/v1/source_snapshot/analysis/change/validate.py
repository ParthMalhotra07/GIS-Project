"""Reopen and independently validate real cells against configuration and source TIFFs."""
import argparse
import csv
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import platform

import fiona
import numpy as np
import rasterio
from rasterio.crs import CRS
import shapely
from shapely.geometry import shape

from .audit import resolve_verified
from .grid import ROOT, BLOCK, check_alignment, eligible_pixels, fingerprint, load_contract, pixel_to_cell, projected_aoi, select_window


def validate(path, grid, eligible):
    with fiona.open(path, layer='cells') as source:
        if CRS.from_user_input(source.crs) != CRS.from_user_input(grid.crs):
            raise ValueError('GeoPackage CRS mismatch')
        features = [dict(properties=dict(f['properties']), geometry=dict(f['geometry'])) for f in source]
    ids = [f['properties']['cell_id'] for f in features]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate cell IDs')
    rows, cols = np.nonzero(eligible)
    ncols = (grid.width+BLOCK-1)//BLOCK
    expected_blocks = np.unique((rows//BLOCK)*ncols + cols//BLOCK)
    if len(features) != len(expected_blocks):
        raise ValueError(f'Cell count {len(features)} != independent mask count {len(expected_blocks)}')
    assigned = np.zeros(grid.shape, dtype=np.uint16)
    geometries = []
    max_alignment_error = 0.
    for feature in features:
        p, geom = feature['properties'], shape(feature['geometry'])
        r, c = p['source_row_start'], p['source_col_start']
        rs, cs = p['source_row_stop'], p['source_col_stop']
        if not (0 <= r < rs <= grid.height and 0 <= c < cs <= grid.width):
            raise ValueError('Cell window outside source domain')
        if r % BLOCK or c % BLOCK or rs != min(r+BLOCK,grid.height) or cs != min(c+BLOCK,grid.width):
            raise ValueError('Cell is not a canonical 10-pixel block')
        if (p['cell_row'],p['cell_col']) != (r//BLOCK,c//BLOCK) or p['cell_id'] != pixel_to_cell(grid,r,c).item():
            raise ValueError('Cell ID or indices disagree with global source offsets')
        if p['grid_id'] != grid.grid_id or p['source_grid_id'] != grid.source_grid_id or p['aoi_version'] != grid.aoi_version:
            raise ValueError('Cell version mismatch')
        count = int(eligible[r:rs,c:cs].sum())
        if not count or p['eligible_pixel_count'] != count or not np.isclose(p['eligible_area_km2'],count*.0009,rtol=0,atol=1e-12):
            raise ValueError('Eligible denominator or area mismatch')
        if not geom.is_valid or geom.geom_type != 'Polygon' or geom.area != 90000:
            raise ValueError('Invalid or non-square canonical geometry')
        # Independently invert vertices to source pixel coordinates.
        coords = np.asarray(geom.exterior.coords)
        cc, rr = (coords[:,0]-grid.affine.c)/30, (grid.affine.f-coords[:,1])/30
        target = {(c,r),(c+10,r),(c+10,r+10),(c,r+10)}
        actual = set(zip(np.round(cc,8),np.round(rr,8)))
        if actual != target:
            raise ValueError('Geometry does not match global source window')
        max_alignment_error = max(max_alignment_error,float(np.max(np.abs(cc-np.round(cc)))),float(np.max(np.abs(rr-np.round(rr)))))
        assigned[r:rs,c:cs] += 1
        geometries.append(geom)
    if not np.all(assigned[eligible] == 1):
        raise ValueError('Eligible pixels are duplicated or omitted')
    overlap = sum(g.area for g in geometries)-shapely.union_all(geometries).area
    if abs(overlap) > 1e-6:
        raise ValueError(f'Positive area overlap: {overlap}')
    return features, dict(reopened=True, crs=grid.crs, cells=len(features), unique_ids=len(set(ids)),
                          valid_geometries=len(geometries), overlap_area_m2=overlap,
                          eligible_pixels=int(eligible.sum()),
                          partition_exact=bool(np.all(assigned[eligible] == 1)),
                          max_vertex_alignment_error_source_pixels=max_alignment_error,
                          examples=dict(interior=next((f['properties'] for f in features if f['properties']['eligible_pixel_count']==100),None),
                                        boundary=next((f['properties'] for f in features if f['properties']['eligible_pixel_count']<100),None)))


def compare_navya(root, features):
    counts = {f['properties']['cell_id']:f['properties']['eligible_pixel_count'] for f in features}
    diffs = []
    for path in sorted((root/'results/thermal').glob('cell_stats_20*.csv')):
        with path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            n = counts.get(row['cell_id'], 0)
            if n != int(row['eligible_pixels']):
                diffs.append(dict(year=path.stem[-4:],cell_id=row['cell_id'],grid_eligible=n,
                                  navya_eligible=int(row['eligible_pixels'])))
    return diffs


def preview(path, grid, aoi, features, source_raster):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    with rasterio.open(source_raster) as source:
        data = source.read([3,2,1],masked=True).filled(np.nan)
        rgb = np.moveaxis(np.clip(data/.3,0,1),0,-1)
        bounds = source.bounds
    fig, axes = plt.subplots(1,2,figsize=(13,6))
    outlines = [np.asarray(shape(f['geometry']).exterior.coords) for f in features]
    projected = projected_aoi(grid,aoi)
    boundary = np.asarray(projected.exterior.coords)
    for ax in axes:
        ax.imshow(rgb,extent=(bounds.left,bounds.right,bounds.bottom,bounds.top),origin='upper')
        ax.add_collection(LineCollection(outlines,colors='#52d8ee',linewidths=.2))
        ax.plot(boundary[:,0],boundary[:,1],color='#f72e69',linewidth=1.1,label='AOI (densified WGS84 edges)')
        ax.set_aspect('equal'); ax.ticklabel_format(style='plain',useOffset=False)
        ax.set_xlabel('UTM easting (m)'); ax.set_ylabel('UTM northing (m)')
    axes[0].set_title('Real 2020 Dayal RGB + canonical 300 m cells')
    axes[0].set_xlim(bounds.left,bounds.right); axes[0].set_ylim(bounds.bottom,bounds.top)
    axes[1].set_title('North AOI boundary: squares retained, no clipped geometry')
    axes[1].set_xlim(782400,785400); axes[1].set_ylim(1432200,1433450)
    axes[1].legend(loc='lower right',fontsize=7)
    fig.suptitle(f'{grid.grid_id} | {grid.aoi_version} | EPSG:32643',fontsize=9)
    fig.tight_layout(); fig.savefig(path,dpi=150); plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--cells',type=Path,default=ROOT/'analysis/change/cells.gpkg')
    parser.add_argument('--data-dir',type=Path)
    parser.add_argument('--audit',type=Path,default=ROOT/'results/change/phase1/input_audit.json')
    parser.add_argument('--output',type=Path,default=ROOT/'results/change/phase1')
    args = parser.parse_args()
    import os
    data_dir = args.data_dir or Path(os.getenv('GIS_DATA_DIR',args.root/'GIS_DATA_DIR'))
    grid,aoi,config = load_contract(args.root)
    meta = json.loads(args.cells.with_suffix('.metadata.json').read_text())
    for path,sha in meta['source_config_sha256'].items():
        if fingerprint(args.root/path) != sha:
            raise ValueError(f'Configuration changed since generation: {path}')
    if fingerprint(args.cells) != meta['sha256']:
        raise ValueError('GeoPackage changed since generation')
    eligible = eligible_pixels(grid,aoi)
    features,evidence = validate(args.cells,grid,eligible)
    source_path = resolve_verified(args.root,data_dir,args.audit,owner='dayal',product='stack',year=2020,scope='final',version='v1')
    pilot_path = resolve_verified(args.root,data_dir,args.audit,owner='dayal',product='stack',year=2020,scope='pilot',version='v2')
    with rasterio.open(source_path) as source:
        check_alignment(source,grid)
    p = config['pilot_grid']
    window = dict(row=p['row_offset'],col=p['col_offset'],height=p['height'],width=p['width'])
    with rasterio.open(pilot_path) as source:
        check_alignment(source,grid,**window)
    selected = select_window(grid,features,**window)
    rr,cc = np.nonzero(eligible[p['row_offset']:p['row_offset']+p['height'],p['col_offset']:p['col_offset']+p['width']])
    pixel_ids = set(pixel_to_cell(grid,rr+p['row_offset'],cc+p['col_offset']))
    if pixel_ids != {f['properties']['cell_id'] for f in selected}:
        raise ValueError('Pilot IDs disagree with global pixel mapping')
    evidence['pilot'] = dict(cells=len(selected),row_offset=p['row_offset'],col_offset=p['col_offset'],
                             ids_match_global=True,first=selected[0]['properties']['cell_id'],last=selected[-1]['properties']['cell_id'])
    evidence.update(checked_at_utc=datetime.now(timezone.utc).isoformat(), grid_id=grid.grid_id,
                    aoi_version=grid.aoi_version,cell_sha256=meta['sha256'],input_audit_sha256=fingerprint(args.audit),
                    source_config_sha256=meta['source_config_sha256'],real_source_raster=str(source_path.resolve()),
                    implementation_sha256={str(p.relative_to(args.root)):fingerprint(p) for p in sorted((args.root/'analysis/change').glob('*.py'))},
                    real_pilot_raster=str(pilot_path.resolve()),
                    evidence_kind='real configuration, generated GeoPackage and reopened real TIFFs',
                    teammate_access='pending; checks use Dayal local environment')
    args.output.mkdir(parents=True,exist_ok=True)
    diffs = compare_navya(args.root,features)
    with (args.output/'navya_denominator_differences.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=['year','cell_id','grid_eligible','navya_eligible'],lineterminator='\n')
        writer.writeheader(); writer.writerows(diffs)
    evidence['navya_mismatch_cells_by_year'] = {y:sum(d['year']==y for d in diffs) for y in sorted({d['year'] for d in diffs})}
    (args.output/'validation_real.json').write_text(json.dumps(evidence,indent=2)+'\n')
    env = dict(python=platform.python_version(),packages={name:importlib.metadata.version(name) for name in
               ('rasterio','numpy','shapely','pyproj','fiona','matplotlib','pytest')},
               rasterio_gdal=rasterio.__gdal_version__,fiona_gdal=fiona.__gdal_version__)
    (args.output/'environment.json').write_text(json.dumps(env,indent=2)+'\n')
    preview(args.output/'grid_preview.png',grid,aoi,features,source_path)
    print(json.dumps(evidence,indent=2))


if __name__ == '__main__':
    main()
