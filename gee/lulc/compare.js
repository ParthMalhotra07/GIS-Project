// compare.js - Earth Engine classifier comparison for LULC
// Author: Parth Malhotra (BT2024197)
// Project: Electronic City-Anekal, Bengaluru LULC Classification

var xMin = 77.55;
var yMin = 12.65;
var xMax = 77.85;
var yMax = 12.95;

var aoi = ee.Geometry.BBox(xMin, yMin, xMax, yMax);
var pilotAOI = ee.Geometry.BBox(xMin, 12.80, 77.70, yMax);

var CONFIG = {
  year: 2020,
  season: 'dry',
  pilotMode: true,
  eeRoot: 'projects/gis-landcover-bengaluru-515517/assets',
  labelsAsset: 'projects/gis-landcover-bengaluru-515517/assets/labels_2020',
  splitAsset: 'projects/gis-landcover-bengaluru-515517/assets/split',
  driveFolder: 'GIS_LULC',
  exportScale: 30,
  crs: 'EPSG:32643',
  rfTrees: 100,
  cartMinLeaf: 2,
  svmC: 1.0,
  svmGamma: 0.5,
  blockProp: 'block_id',
  splitProp: 'split',
  classProp: 'class_id'
};

var BAND_NAMES = ['blue', 'green', 'red', 'nir', 'swir1', 'swir2'];

function getLandsatComposite(year, targetAoi) {
  var collection;
  var bandMap;

  if (year <= 2011) {
    collection = ee.ImageCollection('LANDSAT/LT05/C02/T1_L2');
    bandMap = {
      SR_B1: 'blue',
      SR_B2: 'green',
      SR_B3: 'red',
      SR_B4: 'nir',
      SR_B5: 'swir1',
      SR_B7: 'swir2'
    };
  } else if (year <= 2021) {
    collection = ee.ImageCollection('LANDSAT/LC08/C02/T1_L2');
    bandMap = {
      SR_B2: 'blue',
      SR_B3: 'green',
      SR_B4: 'red',
      SR_B5: 'nir',
      SR_B6: 'swir1',
      SR_B7: 'swir2'
    };
  } else {
    collection = ee.ImageCollection('LANDSAT/LC09/C02/T1_L2');
    bandMap = {
      SR_B2: 'blue',
      SR_B3: 'green',
      SR_B4: 'red',
      SR_B5: 'nir',
      SR_B6: 'swir1',
      SR_B7: 'swir2'
    };
  }

  var startDate = year + '-01-01';
  var endDate = year + '-04-30';

  function applyScaleFactors(img) {
    var optBands = img.select('SR_B.').multiply(0.0000275).add(-0.2);
    return img.addBands(optBands, null, true).copyProperties(img, img.propertyNames());
  }

  function maskClouds(img) {
    var qa = img.select('QA_PIXEL');
    var cloudMask = qa.bitwiseAnd(1 << 3).eq(0);
    return img.updateMask(cloudMask);
  }

  var srcBands = Object.keys(bandMap);
  var dstBands = srcBands.map(function(b) { return bandMap[b]; });

  var composite = collection
    .filterBounds(targetAoi)
    .filterDate(startDate, endDate)
    .map(applyScaleFactors)
    .map(maskClouds)
    .select(srcBands, dstBands)
    .median()
    .clip(targetAoi);

  return composite;
}

var studyArea = CONFIG.pilotMode ? pilotAOI : aoi;
var year = CONFIG.year;

print('=== LULC Classification | Year: ' + year + ' | Mode: ' + (CONFIG.pilotMode ? 'PILOT' : 'FULL') + ' ===');
print('AOI Bounds:', studyArea);

var image = getLandsatComposite(year, studyArea);
print('Composite bands:', image.bandNames());
Map.centerObject(studyArea, 11);
Map.addLayer(image, {bands: ['red', 'green', 'blue'], min: 0, max: 0.3}, 'RGB Composite ' + year);

var wc = ee.ImageCollection('ESA/WorldCover/v100').first().clip(studyArea);
Map.addLayer(wc, {min: 10, max: 100}, 'WorldCover 2020 (Reference Layer)');
print('WorldCover 2020 reference layer loaded.');
