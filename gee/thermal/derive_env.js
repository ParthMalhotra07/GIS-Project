/**
 * Derive LST Celsius, NDVI, NDBI and open-water NDWI from a Dayal stack.
 * Inputs are already scaled reflectance and kelvin. Existing per-band masks
 * are preserved; each index uses only its two optical bands and its own
 * denominator mask. No normalizedDifference() is used because it masks some
 * negative inputs implicitly.
 */
var OUTPUT_BANDS = ['lst_c', 'ndvi', 'ndbi', 'ndwi'];
var NODATA = -9999;

function deriveEnv(stack) {
  stack = ee.Image(stack);
  var lstK = stack.select('lst_k');
  var red = stack.select('red');
  var nir = stack.select('nir');
  var swir1 = stack.select('swir1');
  var green = stack.select('green');

  function ratio(numerator, denominator, name) {
    var nonzero = denominator.neq(0);
    return numerator.divide(denominator)
      .updateMask(nonzero)
      .rename(name)
      .toFloat();
  }

  var image = ee.Image.cat([
    lstK.subtract(273.15).rename('lst_c').toFloat(),
    ratio(nir.subtract(red), nir.add(red), 'ndvi'),
    ratio(swir1.subtract(nir), swir1.add(nir), 'ndbi'),
    ratio(green.subtract(nir), green.add(nir), 'ndwi')
  ]);
  return image.set({
    band_order: OUTPUT_BANDS.join(','),
    units: 'degC,unitless,unitless,unitless',
    nodata: NODATA,
    reflectance_scaling_applied: true
  });
}

if (typeof exports !== 'undefined') {
  exports.deriveEnv = deriveEnv;
  exports.OUTPUT_BANDS = OUTPUT_BANDS;
  exports.NODATA = NODATA;
}
