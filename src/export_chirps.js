// Paste into https://code.earthengine.google.com/ after uploading the agreed GeoJSON as an asset.
var provinces = ee.FeatureCollection('projects/REPLACE_ME/assets/limites_provincias');
var region = provinces.geometry().bounds(1);
var daily = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').select('precipitation');
var grid = daily.first().projection().getInfo();
var start = ee.Date('2015-11-01');
var metadata = [];
for (var i=0; i<122; i++) {
  var a = start.advance(i,'month');
  var b = a.advance(1,'month');
  var ym = a.format('YYYYMM').getInfo();
  var expected = b.difference(a,'day').getInfo();
  var images = daily.filterDate(a,b);
  var dates = images.aggregate_array('system:time_start').map(function(t){return ee.Date(t).format('YYYY-MM-dd');}).getInfo();
  var unique = dates.filter(function(d,j){return dates.indexOf(d)===j;});
  var complete = dates.length===expected && unique.length===expected;
  metadata.push(ee.Feature(null,{ym:ym,dias_esperados:expected,dias_disponibles:unique.length,fechas:unique.sort().join(';'),serie_completa:complete}));
  var valid = images.map(function(im){return im.updateMask(im.gte(0));});
  var empty = ee.Image.constant(-9999).rename('precipitation').selfMask().updateMask(ee.Image.constant(0));
  var monthly = complete ? valid.sum().updateMask(valid.count().eq(expected)) : empty;
  Export.image.toDrive({image:monthly.rename('precipitation').toFloat().unmask(-9999,false),description:'chirps_v2_final_ecuador_'+ym,folder:'chirps_ecuador',fileNamePrefix:'chirps_v2_final_ecuador_'+ym,region:region,crs:grid.crs,crsTransform:grid.transform,maxPixels:1e9,fileFormat:'GeoTIFF',formatOptions:{noData:-9999}});
}
Export.table.toDrive({collection:ee.FeatureCollection(metadata),description:'chirps_control_diario',folder:'chirps_ecuador',fileFormat:'CSV',selectors:['ym','dias_esperados','dias_disponibles','fechas','serie_completa']});
