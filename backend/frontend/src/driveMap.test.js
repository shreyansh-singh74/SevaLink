import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {driveNetwork, linkedBounds, hasPoint, coords} from './driveMap.js';

const hub = {id:'1',latitude:28.61,longitude:77.1};
const shelter = {id:'1',latitude:28.71,longitude:77.2};
const job = {collectionPointId:'1',shelterRequestId:'1',quantity:60,status:'OPEN'};

test('partial claims preserve both endpoints and exclude cancellations', () => {
  const net = driveNetwork([hub],[shelter],[job,{...job,quantity:20,status:'CLAIMED'},{...job,status:'CANCELLED'}]);
  assert.equal(net.nodes.length,2);
  for (const node of net.nodes) {
    assert.equal(node.jobs.reduce((sum,link)=>sum+link.job.quantity,0),80);
    assert.deepEqual(linkedBounds(net,node.key),[[77.1,28.61],[77.2,28.71]]);
  }
  assert.equal(net.routes.features.length,2);
  assert.deepEqual(net.routes.features[0].geometry.coordinates,[coords(hub),coords(shelter)]);
});

test('no invented routes or coordinates for incomplete records', () => {
  const net = driveNetwork([hub],[{id:'1',latitude:null,longitude:null}],[job,{...job,collectionPointId:'unknown'}]);
  assert.equal(net.missing,2);
  assert.equal(net.routes.features.length,0);
  assert.equal(linkedBounds(net,'request/1'),null);
  assert.deepEqual(linkedBounds(net,'point/1'),[coords(hub),coords(hub)]);
  assert.equal(driveNetwork([hub],[shelter],[]).routes.features.length,0);
});

test('Delhi snapshot and city outline contain valid coordinate pairs', () => {
  const read = name => JSON.parse(readFileSync(new URL('../public/data/'+name,import.meta.url)));
  const directory = read('delhi-shelters.json');
  const plotted = directory.shelters.filter(hasPoint);
  assert.equal(directory.shelters.length,directory.stats.records);
  assert.equal(new Set(plotted.map(s=>coords(s).join(','))).size,directory.stats.uniqueLocations);
  const ring = read('delhi-boundary.geojson').features[0].geometry.coordinates[0];
  assert.deepEqual(ring[0],ring.at(-1));
  for(const [lng,lat] of [...ring,...plotted.map(coords)]) {
    assert.ok(lng>76 && lng<78 && lat>28 && lat<29);
  }
  console.log(directory.shelters.length,'records,',plotted.length,'mapped');
});
