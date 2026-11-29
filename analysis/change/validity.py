"""Shared class validity for local and portable consumers."""
import numpy as np

YEARS = (2005, 2010, 2015, 2020, 2025)


def class_validity(values, masks=None, nodata=0):
    """Reject unknown UNMASKED values; 0, explicit nodata and masks are missing.

    Non-integer values must never be truncated into legitimate class codes.
    Masked invalid-looking values are not observations and are ignored.
    """
    array = np.ma.asarray(values)
    data = np.ma.getdata(array)
    exposed = ~np.ma.getmaskarray(array)
    if masks is not None:
        if np.shape(masks) != data.shape:
            raise ValueError('Class raster mask shape differs from values')
        exposed &= np.asarray(masks) != 0
    missing = data == 0
    if nodata is not None:
        missing |= data == nodata
    codes = np.isin(data, [1, 2, 3, 4])
    bad = exposed & ~missing & ~codes
    if np.any(bad):
        raise ValueError(f'Unexpected unmasked class values: {np.unique(data[bad])[:12].tolist()}')
    return exposed & ~missing & codes
