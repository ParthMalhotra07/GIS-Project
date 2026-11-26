/* Landsat 8 C2 T1 L2SP, 2015/2020 pilot only. Generate a Code Editor script with
 * python -m gee.prep.pilot code-editor --output /tmp/dayal_2020.js
 * CONTRACT is injected from the versioned JSON files; never retype a grid.
 */
var YEAR = typeof CONTRACT !== 'undefined' && CONTRACT.year ? CONTRACT.year : 2020;
var REGION_MODE = 'pilot';
var SR = ['SR_B2','SR_B3','SR_B4','SR_B5','SR_B6','SR_B7'];
var OPT = ['blue','green','red','nir','swir1','swir2'];

function selectCollection(aoi) {
  if ((YEAR !== 2015 && YEAR !== 2020) || REGION_MODE !== 'pilot') {
    throw new Error('Only YEAR=2015/2020 and REGION_MODE=pilot are authorized');
  }
  return ee.ImageCollection('LANDSAT/LC08/C02/T1_L2')
    .filterBounds(aoi)
    .filterDate(YEAR + CONTRACT.grid.season.start_inclusive.slice(4), YEAR + CONTRACT.grid.season.end_exclusive.slice(4))
    .filter(ee.Filter.eq('PROCESSING_LEVEL', 'L2SP'))
    .sort('system:time_start');
}
function maskObservation(img) {
  // QA_PIXEL bits 0–5: fill, dilated cloud, cirrus, cloud, shadow, snow.
  // Bit 7 water is deliberately retained. Conservative QA_RADSAT == 0
  // also excludes terrain occlusion. DN fill is rejected BEFORE scaling.
  var clear = img.select('QA_PIXEL').bitwiseAnd(63).eq(0)
    .and(img.select('QA_RADSAT').eq(0));
  var sr = img.select(SR);
  var jointOpt = sr.mask().reduce(ee.Reducer.min())
    .and(sr.gt(0).reduce(ee.Reducer.min())).and(clear);
  var temp = img.select('ST_B10');
  return ee.Image(sr.updateMask(jointOpt).addBands(temp.updateMask(clear.and(temp.gt(0))))
    .copyProperties(img, ['system:time_start','LANDSAT_PRODUCT_ID','SPACECRAFT_ID',
      'WRS_PATH','WRS_ROW','CLOUD_COVER','PROCESSING_LEVEL']));
}
function scaleObservation(img) {
  return ee.Image(img.select(SR).multiply(0.0000275).add(-0.2).rename(OPT)
    .addBands(img.select('ST_B10').multiply(0.00341802).add(149).rename('lst_k'))
    .copyProperties(img, ['system:time_start','LANDSAT_PRODUCT_ID','SPACECRAFT_ID',
      'WRS_PATH','WRS_ROW','CLOUD_COVER','PROCESSING_LEVEL']));
}
function composite(collection, aoi) {
  var prepared = collection.map(maskObservation).map(scaleObservation);
  return {
    stack: prepared.median().select(OPT.concat(['lst_k'])).float().clip(aoi),
    qa: prepared.select(['blue','lst_k']).count().rename(['n_opt','n_temp'])
      .unmask(0, false).uint16().clip(aoi)
  };
}
function exportProducts(images, region, sourceCount) {
  var p = CONTRACT.grid.pilot_grid;
  var ids = CONTRACT.assetIds;
  if (!ids || !ids.stack || !ids.qa) throw new Error('Verified asset root required');
  ['stack','qa'].forEach(function(product) {
    var image = images[product].set({year:YEAR, scope:REGION_MODE,
      grid_id:p.grid_id, source_scene_count:sourceCount,
      producing_commit:CONTRACT.commit, version:CONTRACT.version,
      start_inclusive:YEAR + CONTRACT.grid.season.start_inclusive.slice(4),
      end_exclusive:YEAR + CONTRACT.grid.season.end_exclusive.slice(4),
      band_order_json:JSON.stringify(product === 'stack' ? OPT.concat(['lst_k']) : ['n_opt','n_temp']),
      band_units_json:JSON.stringify(product === 'stack' ? ['reflectance','reflectance','reflectance','reflectance','reflectance','reflectance','kelvin'] : ['observations','observations']), export_region_edge_inset_m:1});
    // Asset export preserves PER-BAND masks; never unmask(-9999) in an asset.
    Export.image.toAsset({image:image,
      description:'dayal_'+CONTRACT.version+'_'+product+'_'+YEAR+'_asset',
      assetId:ids[product], crs:CONTRACT.grid.crs, crsTransform:p.transform,
      region:region, maxPixels:1e7, pyramidingPolicy:{'.default':'sample'}});
    Export.image.toDrive({image:product === 'stack' ? image.unmask(-9999,false) : image,
      description:'dayal_'+CONTRACT.version+'_'+product+'_'+YEAR+'_drive',
      folder:CONTRACT.driveFolder, fileNamePrefix:product+'_'+YEAR,
      crs:CONTRACT.grid.crs, crsTransform:p.transform, region:region,
      fileFormat:'GeoTIFF', formatOptions:product === 'stack' ?
        {cloudOptimized:true,noData:-9999} : {cloudOptimized:true}, maxPixels:1e7});
  });
}
function main() {
  if (typeof CONTRACT === 'undefined') throw new Error('Generate CONTRACT using pilot.py');
  var aoi = ee.Geometry(CONTRACT.aoi.features[0].geometry, null, false);
  var p = CONTRACT.grid.pilot_grid;
  // Inset is smaller than half a pixel; all intended pixel centers stay included.
  var b = p.bounds;
  var region = ee.Geometry.Rectangle([b[0]+1,b[1]+1,b[2]-1,b[3]-1], CONTRACT.grid.crs, false);
  var source = selectCollection(aoi);
  source.size().evaluate(function(count, error) {
    if (error) throw new Error(error);
    if (!count) throw new Error('EMPTY_COLLECTION: no L2SP scenes in declared AOI/window');
    if (count > 65535) throw new Error('QA UInt16 count overflow');
    // Preserve source metadata before median; CLI persists these as scenes.csv.
    print('Source acquisitions', source.toList(count).map(function(x) {
      return ee.Image(x).toDictionary(['system:index','system:time_start',
        'LANDSAT_PRODUCT_ID','SPACECRAFT_ID','WRS_PATH','WRS_ROW','CLOUD_COVER','PROCESSING_LEVEL']);
    }));
    var images = composite(source, aoi);
    Map.centerObject(region); Map.addLayer(images.stack, {bands:['red','green','blue'],min:0,max:0.3}, '2020');
    exportProducts(images, region, count);
  });
}
if (typeof module !== 'undefined') {
  module.exports = {maskObservation:maskObservation, scaleObservation:scaleObservation,
    composite:composite, selectCollection:selectCollection, SR:SR, OPT:OPT};
} else { main(); }
