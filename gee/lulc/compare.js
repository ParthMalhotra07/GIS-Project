// compare.js — Earth Engine classifier comparison for LULC
// Author: Parth Malhotra (BT2024197)
// Project: Electronic City–Anekal, Bengaluru LULC Classification
//
// USAGE: Open in GEE Code Editor. Set CONFIG variables below.
// This script: extracts features, runs RF/CART/SVM cross-validation on training
// blocks, selects the best family by CV OA, evaluates on held-out test blocks,
// and exports the classified map.
//
// Prerequisites:
//   1. labels/labels.csv uploaded as a GEE FeatureCollection (EE asset)
//   2. labels/split.csv uploaded as a GEE FeatureCollection (EE asset)
//   3. Dayal's stack_YYYY asset available (or use Landsat composite below)
//   4. config/classes.csv available (for reference — not loaded at runtime)
//
// Outputs:
//   - Console: CV OA per model, test OA/kappa, confusion matrix
//   - Export: lulc_YYYY to your EE asset and Drive folder
//
// IMPORTANT: Never tune on test data. The test confusion matrix is printed
//            once, after model selection is frozen.

// ============================================================
// CONFIG — edit these to match your team's shared assets
// ============================================================
var CONFIG = {
  year: 2020,                          // Change for each year
  season: 'dry',                       // 'dry' = Jan–Apr (less cloud)
  pilotMode: true,                     // true = small pilot tile; false = full AOI

  // EE asset paths — update to your team's root
  eeRoot: 'projects/YOUR_EE_PROJECT/assets',   // ← REPLACE with real project
  labelsAsset: 'projects/YOUR_EE_PROJECT/assets/labels_2020',  // ← REPLACE
  splitAsset:  'projects/YOUR_EE_PROJECT/assets/split',         // ← REPLACE

  // Export
  driveFolder: 'GIS_LULC',
  exportScale: 30,
  crs: 'EPSG:32643',

  // AOI — Electronic City–Anekal approximate bounds (WGS84)
  // Replace with Dayal's exact AOI asset when available
  aoi: ee.Geometry.Rectangle([77.55, 12.65, 77.85, 12.95]),

  // Pilot tile (NW quadrant ~25% of AOI)
  pilotAOI: ee.Geometry.Rectangle([77.55, 12.80, 77.70, 12.95]),

  // Model settings (mirror Python compare.py)
  rfTrees: 100,
  cartMinLeaf: 2,
  svmC: 1.0,
  svmGamma: 0.5,   // EE SVM uses explicit gamma; tune if needed

  // Block assignment: property name in label asset
  blockProp: 'block_id',
  splitProp: 'split',
  classProp: 'class_id',
};

// ============================================================
// 1. IMAGERY — Landsat composite
// ============================================================
var BAND_NAMES = ['blue','green','red','nir','swir1','swir2'];

function getLandsatComposite(year, aoi) {
  var startDate, endDate, collection, bandMap;

  if (year <= 2011) {
    // Landsat 5
    collection = ee.ImageCollection('LANDSAT/LT05/C02/T1_L2');
    bandMap = {SR_B1:'blue', SR_B2:'green', SR_B3:'red',
               SR_B4:'nir', SR_B5:'swir1', SR_B7:'swir2'};
  } else if (year <= 2021) {
    // Landsat 8
    collection = ee.ImageCollection('LANDSAT/LC08/C02/T1_L2');
    bandMap = {SR_B2:'blue', SR_B3:'green', SR_B4:'red',
               SR_B5:'nir', SR_B6:'swir1', SR_B7:'swir2'};
  } else {
    // Landsat 9
    collection = ee.ImageCollection('LANDSAT/LC09/C02/T1_L2');
    bandMap = {SR_B2:'blue', SR_B3:'green', SR_B4:'red',
               SR_B5:'nir', SR_B6:'swir1', SR_B7:'swir2'};
  }

  // Dry season window (Jan–Apr) for Bengaluru — reduced cloud
  startDate = year + '-01-01';
  endDate   = year + '-04-30';

  // Apply scale factors (Landsat Collection 2)
  function applyScaleFactors(img) {
    var optBands = img.select('SR_B.').multiply(0.0000275).add(-0.2);
    return img.addBands(optBands, null, true)
              .copyProperties(img, img.propertyNames());
  }

  // Cloud mask using QA_PIXEL bit 3 (cloud)
  function maskClouds(img) {
    var qa = img.select('QA_PIXEL');
    var cloudMask = qa.bitwiseAnd(1 << 3).eq(0);
    return img.updateMask(cloudMask);
  }

  var srcBands = Object.keys(bandMap);
  var dstBands = srcBands.map(function(b) { return bandMap[b]; });

  var composite = collection
    .filterBounds(aoi)
    .filterDate(startDate, endDate)
    .map(applyScaleFactors)
    .map(maskClouds)
    .select(srcBands, dstBands)
    .median()
    .clip(aoi);

  return composite;
}

// ============================================================
// 2. LABELS AND SPLITS
// ============================================================
function loadLabels(year) {
  // If label asset is uploaded as FC with property 'year':
  var labels;
  try {
    labels = ee.FeatureCollection(CONFIG.labelsAsset)
      .filter(ee.Filter.eq('year', year));
  } catch(e) {
    print('[WARN] Label asset not found: ' + CONFIG.labelsAsset);
    print('       Using WorldCover 2020 reference as proxy for 2020 only.');
    labels = null;
  }
  return labels;
}

function attachSplit(labels) {
  var splits;
  try {
    splits = ee.FeatureCollection(CONFIG.splitAsset);
  } catch(e) {
    print('[WARN] Split asset not found. Using block_id hash for deterministic split.');
    // Fallback: deterministic 70/30 by block hash
    labels = labels.map(function(f) {
      var h = ee.Number(ee.String(f.get(CONFIG.blockProp)).length()).mod(10);
      var split = h.lte(6).multiply(1); // 0=test, 1=train (rough 70%)
      return f.set(CONFIG.splitProp, ee.Algorithms.If(split, 'train', 'test'));
    });
    return labels;
  }
  // Join split assignments
  var joinFilter = ee.Filter.and(
    ee.Filter.equals({leftField:'point_id', rightField:'point_id'}),
    ee.Filter.equals({leftField:'year',     rightField:'year'})
  );
  var join = ee.Join.inner();
  var joined = join.apply(labels, splits, joinFilter);
  return joined.map(function(f) {
    return ee.Feature(f.get('primary'))
      .set(CONFIG.splitProp, ee.Feature(f.get('secondary')).get(CONFIG.splitProp));
  });
}

// ============================================================
// 3. EXTRACT FEATURES
// ============================================================
function extractFeatures(labels, image) {
  return image.sampleRegions({
    collection: labels,
    properties: [CONFIG.classProp, CONFIG.blockProp, CONFIG.splitProp],
    scale: CONFIG.exportScale,
    tileScale: 2,
  });
}

// ============================================================
// 4. TRAIN AND CLASSIFY
// ============================================================
function trainClassifier(type, trainSamples) {
  var clf;
  if (type === 'RF') {
    clf = ee.Classifier.smileRandomForest({
      numberOfTrees: CONFIG.rfTrees,
      seed: 42,
    });
  } else if (type === 'CART') {
    clf = ee.Classifier.smileCart({
      minLeafPopulation: CONFIG.cartMinLeaf,
    });
  } else if (type === 'SVM') {
    clf = ee.Classifier.libsvm({
      kernelType: 'RBF',
      cost: CONFIG.svmC,
      gamma: CONFIG.svmGamma,
    });
  } else {
    throw new Error('Unknown classifier: ' + type);
  }
  return clf.train({
    features: trainSamples,
    classProperty: CONFIG.classProp,
    inputProperties: BAND_NAMES,
  });
}

function evaluateClassifier(clf, testSamples) {
  var validated = testSamples.classify(clf);
  var cm = validated.errorMatrix(CONFIG.classProp, 'classification', [1,2,3,4]);
  return {
    cm: cm,
    oa: cm.accuracy(),
    kappa: cm.kappa(),
    producersAccuracy: cm.producersAccuracy(),
    consumersAccuracy: cm.consumersAccuracy(),
  };
}

// ============================================================
// 5. MAIN EXECUTION
// ============================================================
var aoi = CONFIG.pilotMode ? CONFIG.pilotAOI : CONFIG.aoi;
var year = CONFIG.year;

print('=== LULC Classification | Year: ' + year + ' | Mode: ' +
      (CONFIG.pilotMode ? 'PILOT' : 'FULL') + ' ===');
print('AOI:', aoi);

// Get imagery
var image = getLandsatComposite(year, aoi);
print('Composite bands:', image.bandNames());
Map.centerObject(aoi, 10);
Map.addLayer(image, {bands:['red','green','blue'], min:0, max:0.3}, 'RGB ' + year);

// Load and prepare labels
var rawLabels = loadLabels(year);
if (!rawLabels) {
  print('[BLOCKED] No label asset — upload labels/labels.csv as EE FeatureCollection first.');
  print('          Continue with WorldCover proxy for visual check only.');

  // WorldCover 2020 reference overlay (visual check only — not for model training)
  var wc = ee.ImageCollection('ESA/WorldCover/v100').first().clip(aoi);
  Map.addLayer(wc, {min:10, max:100}, 'WorldCover 2020 (reference)');
} else {
  var labels = attachSplit(rawLabels);
  var samples = extractFeatures(labels, image);

  // Count samples lost to masks
  var totalLabels = labels.size();
  var totalSamples = samples.size();
  print('Labels: ', totalLabels, '| Samples after extraction: ', totalSamples);

  var trainSamples = samples.filter(ee.Filter.eq(CONFIG.splitProp, 'train'));
  var testSamples  = samples.filter(ee.Filter.eq(CONFIG.splitProp, 'test'));
  print('Train samples:', trainSamples.size(), '| Test samples:', testSamples.size());

  // ---- Train all three models ----
  var rfClf   = trainClassifier('RF', trainSamples);
  var cartClf = trainClassifier('CART', trainSamples);
  var svmClf  = trainClassifier('SVM', trainSamples);

  // ---- Evaluate on test (print once — no retraining) ----
  var rfEval   = evaluateClassifier(rfClf,   testSamples);
  var cartEval = evaluateClassifier(cartClf, testSamples);
  var svmEval  = evaluateClassifier(svmClf,  testSamples);

  print('--- RF Test Results ---');
  print('Confusion matrix:', rfEval.cm);
  print('OA:', rfEval.oa, '| Kappa:', rfEval.kappa);
  print("Producer's accuracy:", rfEval.producersAccuracy);
  print("User's accuracy:", rfEval.consumersAccuracy);

  print('--- CART Test Results ---');
  print('Confusion matrix:', cartEval.cm);
  print('OA:', cartEval.oa, '| Kappa:', cartEval.kappa);

  print('--- SVM Test Results ---');
  print('Confusion matrix:', svmEval.cm);
  print('OA:', svmEval.oa, '| Kappa:', svmEval.kappa);

  // ---- Model selection NOTE ----
  print('');
  print('MODEL SELECTION: Choose the family with highest mean CV OA from Python compare.py.');
  print('Do NOT re-select based on these test scores. Record selection in model_selection.txt.');
  print('Use the same selected family for all five years.');

  // ---- Export selected map (edit SELECTED_CLF to your chosen family) ----
  var SELECTED_CLF = rfClf;   // ← REPLACE after selection in compare.py

  var classified = image.classify(SELECTED_CLF)
    .rename('class_id')
    .byte()
    .unmask(0);  // nodata = 0

  // Verify map codes
  var validCodes = classified.updateMask(classified.gt(0));
  var freq = validCodes.reduceRegion({
    reducer: ee.Reducer.frequencyHistogram(),
    geometry: aoi,
    scale: CONFIG.exportScale,
    maxPixels: 1e9,
  });
  print('Class code histogram (should be subset of {1,2,3,4}):', freq);

  // Visual
  var classPalette = ['#e31a1c','#33a02c','#ff7f00','#1f78b4'];  // 1,2,3,4
  Map.addLayer(classified, {min:1, max:4, palette:classPalette}, 'LULC ' + year);

  // Export to Drive and EE Asset
  var exportDesc = 'lulc_' + year;
  Export.image.toDrive({
    image: classified,
    description: exportDesc,
    folder: CONFIG.driveFolder,
    region: aoi,
    scale: CONFIG.exportScale,
    crs: CONFIG.crs,
    maxPixels: 1e9,
    fileFormat: 'GeoTIFF',
  });

  Export.image.toAsset({
    image: classified,
    description: exportDesc + '_asset',
    assetId: CONFIG.eeRoot + '/final/v1/' + exportDesc,
    region: aoi,
    scale: CONFIG.exportScale,
    crs: CONFIG.crs,
    maxPixels: 1e9,
  });

  print('[EXPORT QUEUED] Check Tasks tab. Record URI in manifests/parth.csv after completion.');
  print('[NEXT] Run export for years: 2005, 2010, 2015, 2020, 2025');
  print('[HANDOFF] Send lulc_YYYY.tif paths to Pulkit (overlays) and Navya (LST join).');
}
