// Isolated script-level checks for the trip page. No live browser, AWS or messages.
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';

const source = readFileSync(new URL('src/trip.html',import.meta.url),'utf8').split('<script>')[1].split('</script>')[0];
const node = tag => ({
  tag, textContent:'', children:[],
  append(child){this.children.push(child)},
  replaceChildren(){this.children=[]},
  reportValidity(){return true}
});
const flatten = n => [n,...n.children.flatMap(flatten)];
const tick = () => new Promise(resolve=>setImmediate(resolve));

async function page(role,initial) {
  const elements = Object.fromEntries(['language','refresh','trip','privacy','error','notice'].map(id=>[id,node(id)]));
  const nodes = ()=>flatten(elements.trip);
  const calls = [];
  const trip={id:'trip-123456',version:1,quantity:20,status:initial};
  const response={driveName:'Test drive', trip,person:{name:'Team'},
    point:{name:'Hub',location:'Gate A',latitude:28,longitude:77,googleUrl:'https://www.google.com/maps/place/28,77'},
    request:{name:'Site',location:'Gate B',contact:'Desk',latitude:28.1,longitude:77.1,googleUrl:'https://example.com/maps',receivingUntil:'2099-01-01T13:00:00Z'},
    coordinatorContact:'Organizer'};
  const ctx=vm.createContext({
    document:{getElementById:id=>elements[id],documentElement:{},createElement:node,querySelectorAll:nodes},
    location:{hash:'#test/trip-123456/'+role+'/secret',pathname:'/trip'},
    window:{confirm:()=>true,addEventListener(){}},URL,
    fetch:async(path,opts)=>{
      const body=JSON.parse(opts.body);
      calls.push(body);
      if(body.action==='problem')return {ok:false,status:409,json:async()=>({error:'Trip changed'})};
      if(body.action!=='view') {
        trip.version++;
        trip.status=({accept:'CLAIMED',collect:'PICKED_UP',deliver:'DELIVERED',receive:'RECEIVED',decline:'DECLINED'})[body.action]||trip.status;
        if(body.action==='receive')trip.received=body.received;
        if(body.action==='handout')trip.distributed=body.count;
      }
      return {ok:true,json:async()=>structuredClone(response)};
    }
  });
  vm.runInContext(source,ctx);
  await tick();
  async function submit(label,value){
    const form=nodes().find(n=>n.tag==='form'&& n.children.some(c=>c.textContent===label));
    assert.ok(form,label);
    if(value!==undefined)Object.assign(flatten(form).find(n=>n.tag==='input'),{value,valueAsNumber:+value});
    form.onsubmit({preventDefault(){}});
    await tick();
  }
  return {elements,nodes,submit,calls,text:()=>nodes().map(n=>n.textContent).join(' ')};
}

test('driver sees both sites and coordinator, sends correct IST, only opens expected map hosts',async()=>{
  const {text,nodes,submit,calls,elements}=await page('driver','ASSIGNED');
  assert.match(text(),/Gate A.*Gate B/);
  assert.match(text(),/Organizer/);
  assert.match(text(),/Desk/);
  const hrefs=nodes().filter(n=>n.tag==='a').map(n=>n.href);
  assert.equal(hrefs.length,4);
  assert.ok(hrefs.every(h=>h.startsWith('https://www.google.com/maps/')&&!h.includes('secret')));
  assert.ok(hrefs.includes('https://www.google.com/maps/place/28,77'));
  await submit('Accept trip','2099-01-01T14:00');
  assert.equal(calls.at(-1).eta,'2099-01-01T08:30:00.000Z');
  await submit('Confirm collection');
  assert.doesNotMatch(text(),/make this trip/);
  await submit('Report delivered');
  assert.deepEqual(calls.map(c=>c.action),['view','accept','collect','deliver']);
  assert.deepEqual(calls.slice(1).map(c=>c.version),[1,2,3]);
  elements.language.onclick();
  assert.match(text(),/कंबल/);
});

test('receiver records short delivery, handout and remaining stock',async()=>{
  const {text,submit,calls}=await page('receiver','DELIVERED');
  assert.doesNotMatch(text(),/Report delivered/);
  await submit('Confirm receipt',17);
  assert.equal(calls.at(-1).received,17);
  await submit('Record handout',15);
  assert.equal(calls.at(-1).count,15);
  assert.match(text(),/Remaining 2/);
  assert.match(text(),/Short at receipt · 3/);
});

test('errors and decline',async()=>{
  const {text,submit,elements}=await page('driver','CLAIMED');
  await submit('Send to coordinator','Delay');
  assert.match(elements.error.textContent,/Trip changed/);
  await submit('I can’t make this trip');
  assert.match(text(),/Declined/);
});
