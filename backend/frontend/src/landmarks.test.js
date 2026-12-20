import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {atPin,nearby} from './landmarks.js';

test('select just one footprint from a group and exclude courtyards', () => {
  const square = (x,y,w) => [[x,y],[x+w,y],[x+w,y+w],[x,y+w],[x,y]];
  const left = [square(0,0,4),square(1,1,2)];
  const right = [square(6,0,1)];
  const features = [{geometry:{type:'MultiPolygon',coordinates:[left,right]}}];
  assert.deepEqual(atPin([6.5,0.5],features).geometry.coordinates,right);
  assert.equal(atPin([2,2],features),null);
  assert.equal(atPin([5,1],features),null);
  assert.deepEqual(atPin([0.5,0.5],features).geometry.coordinates,left);
});

test('nearby results are named, unique, ordered and inside 350 metres', () => {
  const point = (name,y) => ({properties:{name},geometry:{type:'Point',coordinates:[77,28+y]}});
  const places = nearby([77,28],[point('Gate',0.002),point('Gate',0.001),point('Far',0.005),point('',0),point('Shop',0.002)]);
  assert.deepEqual(places,[{name:'Gate',meters:111},{name:'Shop',meters:222}]);
});

test('preserve provenance for landmark hints', () => {
  const data = JSON.parse(readFileSync(new URL('../public/data/delhi-shelters.json',import.meta.url)));
  const rows = data.shelters.filter(row=>row.landmark);
  assert.ok(rows.length && rows.length===data.stats.landmarks);
  assert.ok(rows.every(row=>row.landmarkSourceRow && row.address.includes(row.landmark)));
  assert.match(rows.find(row=>row.id==='007').landmark,/Walled City Museum/);
});
