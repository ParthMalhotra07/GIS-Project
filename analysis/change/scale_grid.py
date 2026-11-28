"""Resolution-aware canonical cells on the unchanged 30 m source lattice."""
import numpy as np
from shapely.geometry import box,mapping


def scale_cells(grid,eligible,block=20):
    if not isinstance(block,int) or block<=0 or np.shape(eligible)!=grid.shape:
        raise ValueError('Positive integer block and full-source eligibility required')
    if np.asarray(eligible).dtype!=bool: raise ValueError('Boolean source eligibility required')
    size=30*block; result=[]
    grid_id=f'{grid.source_grid_id}_{size}M_V1'
    for row in range((grid.height+block-1)//block):
        for col in range((grid.width+block-1)//block):
            r,c=row*block,col*block; rs,cs=min(r+block,grid.height),min(c+block,grid.width)
            count=int(eligible[r:rs,c:cs].sum())
            if not count: continue
            x,y=grid.affine.c+30*c,grid.affine.f-30*r
            props=dict(cell_id=f'S{size}_r{row:03d}_c{col:03d}',cell_row=row,cell_col=col,
                       cell_size_m=size,source_pixel_block=block,source_row_start=r,source_col_start=c,
                       source_row_stop=rs,source_col_stop=cs,eligible_pixel_count=count,
                       eligible_area_km2=count*.0009,grid_id=grid_id,source_grid_id=grid.source_grid_id,
                       aoi_version=grid.aoi_version)
            result.append(dict(properties=props,geometry=mapping(box(x,y-size,x+size,y))))
    if sum(f['properties']['eligible_pixel_count'] for f in result)!=int(np.sum(eligible)):
        raise ValueError('Scale grid does not partition eligible source pixels')
    return result


def pixel_groups(grid,features,persistence,eligible):
    """Integer source windows; 1=definitive persistent, 0=definitive outside.

    Negative codes retain distinct unknown reasons. Pixel-domain assignment is
    independent of display polygons; eligible pixels must be assigned once.
    """
    lookup={r['cell_id']:r for r in persistence}
    if len(lookup)!=len(persistence): raise ValueError('Duplicate persistence cell IDs')
    groups=np.full(grid.shape,-4,dtype='int8'); assignments=np.zeros(grid.shape,dtype='uint8')
    for f in features:
        p=f['properties']; r=lookup.get(p['cell_id'])
        if r is None: code=-4
        else:
            eligible_years=int(r['eligible_years']); tested_years=int(r['tested_years'])
            value=r['persistent']
            value=None if value is None or value=='' else value in (True,1,'True','1')
            if value is not None and (eligible_years!=5 or tested_years!=5):
                raise ValueError('Definitive persistence lacks five eligible/tested years')
            if eligible_years<5: code=-2
            elif tested_years<5 or value is None: code=-3
            else: code=int(value)
        ys=slice(p['source_row_start'],p['source_row_stop']); xs=slice(p['source_col_start'],p['source_col_stop'])
        groups[ys,xs]=code; assignments[ys,xs]+=1
    if not np.all(assignments[eligible]==1): raise ValueError('Study pixels omitted/duplicated by cell mapping')
    return groups
