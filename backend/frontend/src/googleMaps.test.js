import {test} from 'node:test';
import assert from 'node:assert/strict';
import {parseMap,pinURL} from './googleMaps.js';

test('pin data wins over camera and moving it drops original listing',()=>{
  const url='https://www.google.com/maps/place/Gate+Seven/@28.5,77.4,16z/data=!4m1!3d28.62!4d77.24!16sxyz';
  const point=parseMap(url);
  assert.deepEqual(point,{name:'Gate Seven',googleUrl:url,latitude:28.62,longitude:77.24});
  assert.equal(pinURL(point),url);
  assert.equal(pinURL({...point,latitude:28.64}),'https://www.google.com/maps/search/?api=1&query=28.64%2C77.24');
});
test('paste coordinates, Google search links or short URLs',()=>{
  assert.deepEqual(parseMap(' -1.4, 76.2 '),{latitude:-1.4,longitude:76.2});
  assert.equal(parseMap('https://www.google.co.in/maps/search/?api=1&query=28.62%2C77.24').longitude,77.24);
  assert.equal(parseMap('https://maps.google.com/?q=28.62,77.24').latitude,28.62);
  assert.ok(parseMap('https://maps.app.goo.gl/AbC').short);
  assert.ok(parseMap('https://goo.gl/maps/AbC').short);
});
test('no inferred destination from ambiguous or invalid input',()=>{
  for (const value of ['91,77','1,181','https://maps.google.com.evil.com/?q=28,77','https://www.google.com/maps/@28,77,14z',
    'https://google.com/maps/dir/Delhi/Mumbai/data=!3d1!4d2','https://google.com/maps/place/foo/data=!3d1!4d2!3d3!4d4']) {
    assert.throws(()=>parseMap(value));
  }
});
