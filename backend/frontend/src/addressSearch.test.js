import test from 'node:test';
import assert from 'node:assert/strict';
import {mappedMatches, readPin} from './searchPins.js';

test('directory tolerates word order and punctuation, prioritizes names, skips missing pins',()=>{
  const point = {latitude:28.6,longitude:77.2};
  const rows = [
    {...point,id:'001',name:'Hall',address:'Delhi Gate, near Jain Mandir'},
    {...point,id:'002',name:'Delhi Gate',landmark:'Main Bazar'},
    {id:'003',name:'Delhi Gate'}
  ];
  assert.deepEqual(mappedMatches(rows,'delhi GATE'),[rows[1],rows[0]]);
  assert.deepEqual(mappedMatches(rows,'jain, gate'),[rows[0]]);
  assert.deepEqual(mappedMatches(rows,'main bazar'),[rows[1]]);
  assert.deepEqual(mappedMatches(rows,'001'),[rows[0]]);
});

test('short links resolve to the actual place, never a camera center or another short link',async()=>{
  const short = 'https://maps.app.goo.gl/abcdef';
  const long = 'https://www.google.com/maps/place/Delhi+Gate/data=!3d28.6!4d77.2';
  assert.deepEqual(await readPin(short,async()=>long),{
    latitude:28.6,longitude:77.2,name:'Delhi Gate',address:'Delhi Gate',googleUrl:long
  });
  await assert.rejects(readPin(short,async()=>short));
  await assert.rejects(readPin(short,async()=>'https://www.google.com/maps/@28.6,77.2,15z'));
  assert.deepEqual(await readPin('28.6, 77.2'),{latitude:28.6,longitude:77.2,address:''});
});
