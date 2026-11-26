// Navya: run in Code Editor while signed in as YOUR account.
// This checks actual data access, not just that an asset name can be printed.
var stackId = 'projects/gis-landcover-bengaluru-515517/assets/pilot/v2/stack_2020';
var qaId = 'projects/gis-landcover-bengaluru-515517/assets/pilot/v2/qa_2020';
var transform = [30, 0, 785640, 0, -30, 1430340];
var stack = ee.Image(stackId);
var qa = ee.Image(qaId);
print('Stack: seven bands; 400 x 500; EPSG:32643', stack);
print('QA: n_opt, n_temp; same grid', qa);
print('Pilot projection', stack.select('blue').projection());
var sample = stack.addBands(qa).reduceRegion({
  reducer: ee.Reducer.first(),
  geometry: ee.Geometry.Point([77.668, 12.838]),
  crs: 'EPSG:32643', crsTransform: transform, maxPixels: 10
});
sample.evaluate(function(values, error) {
  if (error) {
    print('CONSUMER ACCESS FAIL', error);
  } else {
    print('CONSUMER DATA READ SUCCEEDED — send this output and account identity to Dayal', values);
  }
});
// Reuse transform for pilot processing. lst_k is already scaled kelvin.
// EE preserves per-band masks. TIFF nodata=-9999 must be masked on import.
