// Dayal's small read-only consumer smoke check, NOT Navya's production module.
// Navya: run using YOUR account and an authorized EE compute project.
// Dayal's own successful run does not prove your read access or acceptance.
var YEARS = [2015, 2020];
var ROOT = 'projects/gis-landcover-bengaluru-515517/assets/pilot/v2/';
var transform = [30, 0, 785640, 0, -30, 1430340];
YEARS.forEach(function(year) {
  var stack = ee.Image(ROOT + 'stack_' + year);
  var qa = ee.Image(ROOT + 'qa_' + year);
  print(year + ' stack: seven bands; 400 x 500; EPSG:32643', stack);
  print(year + ' QA: n_opt,n_temp; same grid', qa);
  print(year + ' projection', stack.select('blue').projection());
  var red = stack.select('red'), nir = stack.select('nir');
  var denominator = nir.add(red);
  // Arithmetic preserves QA-valid negative reflectance; mask only a zero sum.
  var ndvi = nir.subtract(red).divide(denominator).updateMask(denominator.neq(0)).rename('smoke_ndvi');
  var celsius = stack.select('lst_k').subtract(273.15).rename('smoke_lst_c');
  var sample = stack.addBands(qa).addBands(ndvi).addBands(celsius).reduceRegion({
    reducer: ee.Reducer.first(), geometry: ee.Geometry.Point([77.668, 12.838]),
    crs: 'EPSG:32643', crsTransform: transform, maxPixels: 100
  });
  sample.evaluate(function(values, error) {
    if (error) print(year + ' CONSUMER ACCESS/SMOKE FAIL', error);
    else print(year + ' CONSUMER DATA READ/SMOKE SUCCEEDED — return output and account identity to Dayal', values);
  });
});
// No environmental rasters or statistics are exported. lst_k is already kelvin.
// EE validity is mask>0, with fractional edge weights; TIFF nodata=-9999.
