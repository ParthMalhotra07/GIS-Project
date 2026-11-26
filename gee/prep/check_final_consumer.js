// Run in Earth Engine Code Editor under your own authorized account/project.
var root = 'projects/gis-landcover-bengaluru-515517/assets/final/v1/';
var point = ee.Geometry.Point([77.668, 12.838]);
var transform = [30, 0, 776640, 0, -30, 1433340];

[2005, 2010, 2015, 2020, 2025].forEach(function(year) {
  var stack = ee.Image(root + 'stack_' + year);
  var qa = ee.Image(root + 'qa_' + year);
  print(year + ' stack / QA projection', stack.projection(), qa.projection());
  stack.addBands(qa).reduceRegion({
    reducer: ee.Reducer.first(),
    geometry: point,
    crs: 'EPSG:32643',
    crsTransform: transform,
    maxPixels: 10
  }).evaluate(function(values, error) {
    if (error) {
      print(year + ' data read failed', error);
      return;
    }
    print(year + ' data read succeeded', values);
  });
});
