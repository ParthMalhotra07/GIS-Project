"""Pixel validity and coverage only; no transition or statistics pipeline."""
import numpy as np

from .grid import cells, check_alignment


def valid_pixels(values, *, nodata=-9999, masks=None):
    """One band: own validity; multiple bands: required-band intersection.

    Preserve numpy masked arrays AND explicit raster masks AND nodata/NaN.
    A rasterio mask uses 0=invalid, nonzero=valid (not a 50% mask threshold).
    """
    values = np.ma.asarray(values)
    data = np.ma.getdata(values)
    valid = ~np.ma.getmaskarray(values) & np.isfinite(data)
    if nodata is not None:
        valid &= data != nodata
    if masks is not None:
        masks = np.asarray(masks)
        if masks.shape != data.shape:
            raise ValueError('Masks and values must have identical shapes')
        valid &= masks != 0
    if valid.ndim == 3:
        return valid.all(axis=0)
    if valid.ndim != 2:
        raise ValueError('Expected (rows,cols) or (bands,rows,cols)')
    return valid


def raster_validity(dataset, grid, bands, **window):
    """Named band selection; LST-only callers pass ['lst_c'] explicitly."""
    check_alignment(dataset, grid, **window)
    if not bands or len(set(bands)) != len(bands):
        raise ValueError('Nonempty distinct required band names required')
    indices = [dataset.descriptions.index(name)+1 for name in bands]
    data = dataset.read(indices, masked=True)
    # read_masks can override a nodata-derived mask; still check both.
    nodata = dataset.nodata
    if nodata is None and all(name in ('lst_c','ndvi','ndbi','ndwi','blue','green','red','nir','swir1','swir2','lst_k') for name in bands):
        nodata = -9999
    if nodata is None and bands == ['class_id']:
        nodata = 0
    return valid_pixels(data, nodata=nodata, masks=dataset.read_masks(indices))


def coverage(grid, eligible, valid):
    """Full-source-grid masks only; absent pilot pixels must not shrink a denominator."""
    eligible, valid = np.asarray(eligible), np.asarray(valid)
    if eligible.dtype != bool or valid.dtype != bool or eligible.shape != grid.shape or valid.shape != grid.shape:
        raise ValueError('Full-grid Boolean eligible and valid masks required')
    result = []
    for feature in cells(grid, eligible):
        p = feature['properties']
        ys = slice(p['source_row_start'], p['source_row_stop'])
        xs = slice(p['source_col_start'], p['source_col_stop'])
        count = int((eligible[ys, xs] & valid[ys, xs]).sum())
        n = p['eligible_pixel_count']  # zero-eligible cells already excluded
        result.append(dict(cell_id=p['cell_id'], eligible_pixel_count=n,
                           valid_pixel_count=count, valid_fraction=count/n,
                           retained=2*count >= n))
    return result
