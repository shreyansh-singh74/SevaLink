import {Button} from '@/components/ui/button';
import {Card} from '@/components/ui/card';
import {Input} from '@/components/ui/input';
import {Field,FieldGroup,FieldLabel} from '@/components/ui/field';
import {ArrowRight} from 'lucide-react';
import {BlanketHandoff} from './Home';
import {useState,useEffect,useRef,useMemo} from 'react';
import TelegramTeam, {TelegramOffers} from './TelegramTeam';
import DriveEntry from './DriveEntry';
import TripBoard from './TripBoard';
import DriveReport from './DriveReport';
import ShelterMap from './ShelterMap';
import {pinURL} from './googleMaps';
import './DriveApp.css';

const base = new URLSearchParams(location.search).get('mode') === 'local' ? '' : (import.meta.env.VITE_API_BASE || '').replace(/\/$/,'');
const keyName = 'blanket:drive:'+base;
function savedDrives() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(keyName+':list') || '[]');
    const last = sessionStorage.getItem(keyName);
    if (last && !saved.some(row=>row.key===last)) saved.unshift({name:'Previous drive',key:last});
    return saved;
  } catch { return []; }
}
const byId = (rows,key) => rows.find(r=>r.id===key);
const sum = (rows,fn) => rows.reduce((n,r)=>n+fn(r),0);
const remaining = r => r.quantity-r.allocatedQuantity;
const open = r => r.confirmed && !r.cancelled && Date.parse(r.receivingUntil)>Date.now();
const active = t => ['ASSIGNED','CLAIMED','PICKED_UP'].includes(t.status);
function spare(s,p) {
  if (!p.available || p.telegramStopped) return 0;
  const reserved=sum(s.trips,t=>t.personId===p.id && active(t)?t.quantity:0);
  return p.wholeLoad && reserved ? 0 : p.capacity-reserved;
}
const time = v => new Date(v).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'numeric',minute:'2-digit'})+' IST';
const tabs = {start:'Overview', places:'Stock & needs', map:'City map', team:'Team', assign:'Assign', trips:'Trips', report:'Report'};

async function command(body) {
  const response = await fetch(base+'/drives',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'});
  const result = await response.json().catch(()=>({}));
  if(!response.ok) throw Object.assign(new Error(result.error || 'Drive unavailable. Check your network and access.'),{status:response.status});
  return result;
}
const resolve = async url => (await command({action:'expand',url})).url;

function Start({enter,busy}) {
  const saved=savedDrives();
  function create(event) {
    event.preventDefault();
    const fields=new FormData(event.currentTarget);
    enter(null,{action:'create',name:fields.get('name'),coordinator:fields.get('coordinator'),
      coordinatorContact:fields.get('coordinatorContact'),simulated:false});
  }
  return <section className="drive-start">
    <div className="drive-welcome">
      <h1>My drives</h1>
      <p>Set up a collection point, add shelter requests and invite your delivery team.</p>
      <BlanketHandoff/>
    </div>
    <div className="drive-forms">
      {saved.length>0 && <details className="recent-drives">
        <summary>Drives in this tab ({saved.length})</summary>
        {saved.map(({name,key},i)=><button className="drive-step" key={i} disabled={busy} onClick={()=>enter(key)}>{name}<ArrowRight size={16}/></button>)}
      </details>}
      <Card className="setup-card">
        <h2>Start a blanket drive</h2>
        <form onSubmit={create}>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="drive-name">Drive name</FieldLabel>
              <Input id="drive-name" name="name" maxLength={70} required placeholder="Delhi winter weekend"/>
            </Field>
            <Field>
              <FieldLabel htmlFor="lead-name">Coordinator name</FieldLabel>
              <Input id="lead-name" name="coordinator" maxLength={60} required autoComplete="name" placeholder="Your name"/>
            </Field>
            <Field>
              <FieldLabel htmlFor="lead-contact">Coordinator contact</FieldLabel>
              <Input id="lead-contact" name="coordinatorContact" maxLength={100} required placeholder="Phone or chat handle" aria-describedby="contact-help"/>
              <small id="contact-help">Volunteers use this to reach you during a trip.</small>
            </Field>
            <Button className="run-action" type="submit" disabled={busy}>{busy?'Creating…':'Create drive'}<ArrowRight size={18}/></Button>
          </FieldGroup>
        </form>
      </Card>
    </div>
  </section>;
}

function Stock({state:s,add,send,busy,go}) {
  return <div className="drive-cols">
    <section className="stock-list"><div className="drive-row"><h2>Pickup points</h2><button className="button primary" onClick={()=>add('point')}>+ Add stock</button></div>
      {!s.points.length && <p>Enter a collection address and count only usable blankets.</p>}
      {s.points.map(p=><article key={p.id} className="panel stock-card">
        <div className="stock-heading"><strong>{p.name}</strong><b>{p.inventory} available</b></div>
        {p.location!==p.name && <p>{p.location}</p>}
        <a href={pinURL(p)} target="_blank" rel="noreferrer">Google Maps ↗</a>
        <details><summary>Record additional donation</summary>
          <form onSubmit={async e=>{e.preventDefault();const form=e.currentTarget;const f=new FormData(form); if(await send({action:'donate',pointId:p.id,quantity:+f.get('quantity'),note:f.get('note')}))form.reset();}}>
            <label className="field">Blankets received<input name="quantity" type="number" min="1" required/></label>
            <label className="field">Donation reference<input name="note" maxLength="120" required/></label>
            <button className="button secondary" disabled={busy}>Add to stock</button>
          </form>
        </details>
      </article>)}
    </section>
    <section className="stock-list"><div className="drive-row"><h2>Shelter requests</h2><button className="button primary" onClick={()=>add('request')}>+ Request</button></div>
      <p><button className="text-button" onClick={()=>go('map')}>Find a Delhi shelter</button></p>
      {s.requests.filter(r=>!r.archived).map(r=><article key={r.id} className="panel stock-card">
        <div className="stock-heading"><strong>{r.name}</strong><b>{r.cancelled?'Retired':remaining(r) ? remaining(r)+' of '+r.quantity+' open' : r.quantity+' allocated'}</b></div>
        {r.location!==r.name && <p>{r.location}</p>}
        {!r.cancelled && <>
          <progress value={r.allocatedQuantity} max={r.quantity} aria-label="Blankets allocated"/>
          <p>{r.confirmed ? (open(r)?'Receive by ':'Window closed ')+time(r.receivingUntil) : 'Draft'} · {r.priority.toLowerCase()} priority</p>
          <div className="drive-row"><a href={pinURL(r)} target="_blank" rel="noreferrer">Google Maps ↗</a>
            <button className="text-button" onClick={()=>add('update',r)}>Edit request</button></div></>}
      </article>)}
    </section>
  </div>;
}

function Assign({state:s,send,busy,go}) {
  const [choice,setChoice] = useState(null);
  const [person,setPerson] = useState('');
  const rows=s.plan;
  const [pointId,requestId]=choice || [rows[0]?.collectionPointId,rows[0]?.shelterRequestId];
  const point=byId(s.points,pointId),request=byId(s.requests,requestId);
  const suggestion=rows.find(j=>j.collectionPointId===pointId&&j.shelterRequestId===requestId);
  const capacity=spare(s,byId(s.people,person)||{});
  const max=Math.min(point?.inventory||0,request?remaining(request):0,capacity||0);
  const floor=request?.minimumLoad||1;
  const proposed=Math.min(max,suggestion?.quantity||max);
  const amount=request && remaining(request)>proposed && remaining(request)-proposed<floor ? remaining(request)-floor : proposed;
  return <div className="drive-cols">
    <section className="panel"><h2>Suggested loads</h2>
      <p>Confirmed requests only. Urgency comes first, then straight-line distance. Check road access with the driver.</p>
      {!rows.length && <p>No eligible matches. Check available stock, minimum loads, confirmations and closing times. <button className="text-button" onClick={()=>go('places')}>Review records</button></p>}
      {rows.map(row=><button className="drive-match" key={row.collectionPointId+row.shelterRequestId} aria-pressed={row===suggestion}
        onClick={()=>setChoice([row.collectionPointId,row.shelterRequestId])}>
        <strong>{byId(s.points,row.collectionPointId).name} → {byId(s.requests,row.shelterRequestId).name}</strong>
        <span>{byId(s.requests,row.shelterRequestId).priority} · {row.quantity} blankets</span></button>)}
    </section>
    <form className="panel" onSubmit={async e=>{e.preventDefault(); const quantity=Number(new FormData(e.currentTarget).get('quantity'));
      if(await send({action:'assign',collectionPointId:pointId,shelterRequestId:requestId,personId:person,quantity}))go('trips');}}>
      <h2>{base?'Assign manually':'Assign a trip'}</h2>
      <label className="field">Collect from<select required value={pointId||''} onChange={e=>setChoice([e.target.value,requestId])}>
        <option value="">Choose pickup</option>{s.points.filter(p=>p.inventory).map(p=><option key={p.id} value={p.id}>{p.name} · {p.inventory} available</option>)}</select></label>
      <label className="field">Deliver to<select required value={requestId||''} onChange={e=>setChoice([pointId,e.target.value])}>
        <option value="">Choose request</option>{s.requests.filter(r=>open(r)&&remaining(r)>0).map(r=><option key={r.id} value={r.id}>{r.name} · {remaining(r)} needed</option>)}</select></label>
      {request && <p>{request.location} · Receive by {time(request.receivingUntil)}</p>}
      <label className="field">Volunteer or distributor<select required value={person} onChange={e=>setPerson(e.target.value)}>
        <option value="">Select a person</option>{s.people.filter(p=>!p.telegramStopped).map(p=><option key={p.id} value={p.id} disabled={spare(s,p)<floor}>{p.name} · {p.wholeLoad?(spare(s,p)?'Available':'Busy'):spare(s,p)+' free'}</option>)}</select></label>
      <button type="button" className="text-button" onClick={()=>go('team')}>Manage team</button>
      <label className="field">Blankets on this trip<input key={[pointId,requestId,person,amount].join(':')} type="number" min={floor} max={max} name="quantity" required defaultValue={amount>=floor?amount:''}/></label>
      <p>Minimum {floor} · {max} can be assigned now. Smaller loads leave the other blankets available.</p>
      <button disabled={busy || max<floor} className="button primary">Reserve & assign</button>
    </form>
  </div>;
}

function Overview({state:s,go,add}) {
  const requests=s.requests.filter(r=>!r.cancelled);
  const missing=sum(requests,remaining);
  const total=sum(requests,r=>r.quantity);
  const delivered=sum(s.trips,t=>t.distributed);
  const awaitingReceipt=sum(s.trips,t=>t.status==='DELIVERED'?t.quantity:0);
  const inTransit=sum(s.trips,t=>t.status==='PICKED_UP'?t.quantity:0);
  const issues=s.trips.filter(t=>t.problem || (t.status==='RECEIVED' && t.received+(t.resolved||0)<t.quantity)
    || (t.status==='ASSIGNED' && Date.now()-Date.parse(t.createdAt)>1800000)
    || (['PICKED_UP','CLAIMED'].includes(t.status) && Date.parse(t.eta)<Date.now()));
  const drafts=requests.filter(r=>remaining(r)>0&&!open(r));
  const hasTrips=s.trips.some(t=>active(t)||t.status==='DELIVERED'||t.received-t.distributed-(t.heldReturn||0)>0);
  const steps=[
    [s.points.length>0,'Add a pickup point',()=>s.points.length?go('places'):add('point')],
    [!!requests.length&&!drafts.length,'Add a shelter on the map',()=>go(requests.length?'places':'map')],
    [s.people.some(p=>!p.telegramStopped) || s.joinUntil*1000>Date.now(),base?'Invite volunteers':'Add your team',()=>go('team')],
    [(s.broadcast && !!s.plan.length) || (!!s.trips.length&&!missing),base?'Publish or assign loads':'Assign remaining loads',()=>go('assign')],
    [!!delivered&&!hasTrips&&!issues.length&&!missing,'Confirm receipts & handouts',()=>go('trips')],
    [s.closed,'Reconcile and close',()=>go('report')],
  ];
  const next=issues.length?['','Review flagged trips',()=>go('trips')]
    :awaitingReceipt ? ['', 'Record receipt',()=>go('trips')]
    :hasTrips && (!s.plan.length || !s.people.some(p=>spare(s,p)>0)) ? ['', 'View trips',()=>go('trips')]
    :missing && !s.plan.length && s.points.length ? ['','Review stock & needs',()=>go('places')]
    :missing && s.broadcast && !s.people.some(p=>p.available) ? ['', 'View team',()=>go('team')]
    :s.broadcast && missing && s.plan.length && steps.slice(0,3).every(step=>step[0]) ? ['', 'View published offers',()=>go('assign')]
    :steps.find(a=>!a[0]);
  return <>
    <section className="drive-hero"><div>
      {total || s.closed ? <>
        <p>{s.closed?'Drive closed':'Blankets handed out'}</p><h1>{delivered} <span>of {total}</span></h1>
        <progress aria-label="Handed out" max={total||1} value={delivered}/>
      </> : <>
        <p>Blankets ready for pickup</p><h1>{sum(s.points,p=>p.inventory)}</h1>
      </>}
    </div>
      {next&&!s.closed?<button className="button primary" onClick={next[2]}>{next[1]} →</button>:<button className="button primary" onClick={()=>go('report')}>View report</button>}
    </section>
    {base && !s.closed && <div className="drive-strip">
      <span>Telegram · {s.people.filter(p=>p.telegram && !p.telegramStopped).length} joined · {s.broadcast?'Offers open':'Offers off'}</span>
      <button className="text-button" onClick={()=>go('team')}>Invite volunteers on Telegram</button>
    </div>}
    <div className="drive-cols">
      <article className="panel"><div className="drive-row"><h2>Run checklist</h2><small>{steps.filter(step=>step[0]).length} of {steps.length} complete</small></div>
        {steps.map(([done,label,click])=><button key={label} className="drive-step" data-done={!!done} aria-label={label+(done?', complete':', pending')} disabled={s.closed} onClick={click}><span aria-hidden="true">{done?'✓':''}</span>{label}</button>)}
      </article>
      <article className="panel"><h2>Blanket counts</h2>
        {[['Available at hubs',sum(s.points,p=>p.inventory)],['Unassigned demand',missing],['In transit',inTransit],['Delivered · awaiting receipt',awaitingReceipt],['Received',sum(s.trips,t=>t.received)],['Handed out',delivered]].map(([label,n])=><div key={label} className="drive-line drive-row">{label}<b>{n}</b></div>)}
        {drafts.length>0&&<button className="text-button" onClick={()=>go('places')}>{drafts.length} requests need confirmation or new hours</button>}
        {issues.map(t=><p key={t.id}><button className="text-button" onClick={()=>go('trips')}>#{t.id.slice(-6)} · {t.problem || (t.status==='RECEIVED'?'Count mismatch':'Follow up with driver')}</button></p>)}
      </article>
    </div>
  </>;
}

export default function DriveApp() {
  const [state,setState]=useState(null);
  const [access,setAccess]=useState(null);
  const [page,setPage]=useState('start');
  const [entry,setEntry]=useState(null);
  const [busy,setBusy]=useState(false);
  const [invite,setInvite]=useState(null);
  const [link,setLink]=useState(null);
  const [error,setError]=useState('');
  const [offline,setOffline]=useState(false);
  const [mapFocus,setMapFocus]=useState(null);
  const sequence=useRef(0);
  const saving=useRef(false);
  const go = key => {
    setMapFocus(null);
    setPage(key); setEntry(null); setError('');
    window.scrollTo(0,0);
  };
  const add = (kind,seed) => {
    setEntry({kind,seed,version:state.version});setError('');window.scrollTo(0,0);
  };
  useEffect(()=>{document.title=(state?.name||'My drives')+' · SevaLink';},[state?.name]);
  function apply(result) {
    if(result.state.closed){setPage('report');setEntry(null);setLink(null);}
    if(result.code)setInvite({code:result.code,until:result.state.joinUntil});
    else setInvite(previous=>previous?.until===result.state.joinUntil?previous:null);
    setState(result.state);setOffline(false);
  }
  async function enter(saved,create) {
    if(busy)return;
    setBusy(true);
    setError('');
    try {
      const [driveId,token]=(saved||'').split('.');
      const result=await command(create||{driveId,token,action:'view'});
      const auth={driveId:result.state.id,token:result.owner||token};
      setAccess(auth);
      apply(result);
      try {
        const key=auth.driveId+'.'+auth.token;
        const list=savedDrives().filter(row=>row.key!==key);
        list.unshift({key,name:result.state.name});
        sessionStorage.setItem(keyName+':list',JSON.stringify(list));
        sessionStorage.setItem(keyName,key);
      } catch {setError('Browser storage unavailable. Keep this page open to manage the drive.');}
    } catch(err) {setError(err.message);}
    finally {setBusy(false);}
  }
  async function refresh() {
    if(!access || saving.current)return;
    const id=++sequence.current;
    try {
      const result=await command({...access,action:'view'});
      if(id===sequence.current) apply(result);
    } catch {if(id===sequence.current)setOffline(true);}
  }
  useEffect(()=>{
    if(!access||!state||state.closed)return;
    const update=()=>{if(!document.hidden)refresh();};
    const timer=setInterval(update,base && ['team','assign','trips','start'].includes(page) ? 4000 : 10000);
    document.addEventListener('visibilitychange',update);
    return ()=>{clearInterval(timer);document.removeEventListener('visibilitychange',update);};
  },[access,state?.closed,page]);
  async function send(body) {
    if(saving.current)return false;
    saving.current=true;sequence.current++;setBusy(true);setError('');
    try {
      const result=await command({...body,...access,version:entry?.kind==='update'?entry.version:state.version});
      apply(result);
      if(result.link)setLink({role:body.role,tripId:body.tripId,url:new URL(result.link,location.origin).href});
      else if(['transfer','decline','close','return'].includes(body.action))setLink(null);
      if(entry) {
        go(page);
        if(page==='map' && ['request','point'].includes(body.action)) {
          const added = result.state[body.action==='request'?'requests':'points'].at(-1);
          if (added) setMapFocus(body.action+'/'+added.id);
        }
      }
      return true;
    } catch(err) {
      setError(err.message);window.scrollTo(0,0);
      if(err.status===409){if(entry?.kind==='update')setEntry(null);setTimeout(refresh,0);}
      return false;
    } finally {saving.current=false;setBusy(false);}
  }
  const map=page==='map'&&!entry;
  const rows=useMemoTrips(state);
  return <main className={'shell drive-app'+(map?' map-page':'')}>
    <header className="topbar">
      <a className="brand" href="#home">SevaLink</a>
      {state && <nav aria-label="Drive navigation" className="work-nav">{Object.entries(tabs).filter(([k])=>!state.closed||['start','trips','report'].includes(k)).map(([k,label])=>
        <button key={k} aria-current={page===k?'page':undefined} onClick={()=>go(k)}>{label}</button>)}</nav>}
      {state?<button className="text-button" onClick={()=>{go('start');setState(null);setAccess(null);setInvite(null);setLink(null);sequence.current++;}} disabled={busy}>My drives</button>:<a href="#home">Back home</a>}
    </header>
    <div id="workspace">
      {error && <div className="drive-error" role="alert">{error} <button onClick={()=>setError('')}>Dismiss</button></div>}
      {!state ? <Start {...{enter,busy}}/> : <>
        <div className="drive-strip"><strong>{state.name}{state.closed?' · Closed':state.simulated?' · Rehearsal':''}</strong>
          {map && state.plan.length>0 && (!state.people.some(p=>!p.telegramStopped)
            ? <button className="text-button" onClick={()=>go('team')}>Next, add your team →</button>
            : <button className="text-button" onClick={()=>go('assign')}>Review loads →</button>)}
          {offline && <button className="text-button" onClick={refresh}>Connection lost · Retry</button>}</div>
        {entry ? <DriveEntry key={entry.kind+(entry.seed?.id||'')} {...entry} coordinator={state.coordinator} coordinatorContact={state.coordinatorContact} {...{send,busy,resolve}} cancel={()=>setEntry(null)}/> : <>
          {page==='start' && <Overview state={state} go={go} add={add}/>}
          {page==='places' && <Stock {...{state,add,send,busy,go}}/>}
          {page==='team' && <div className={base?'drive-cols':''}>
            {base && <TelegramTeam {...{state,invite,send,busy,go,time}}/>}
            <article className="panel">
            <div className="drive-row"><h2>Volunteers & distributors</h2><button className="button secondary" onClick={()=>add('person')}>+ Add manually</button></div>
            <p>{base?'Volunteers appear here after joining through the bot. Add anyone without Telegram manually.':'Telegram requires an AWS drive. Add people manually for this local session.'}</p>
            {state.people.map(p=><div className="drive-line drive-row" key={p.id}><div><strong>{p.name} · {p.kind}</strong><p>{p.telegram?'Telegram':p.contact} · {p.wholeLoad?(spare(state,p)?'Available':'Busy or offline'):spare(state,p)+' of '+p.capacity+' capacity free'}</p></div>
              {p.telegramStopped ? <span>Left team</span> : <button disabled={busy} className="button secondary" onClick={()=>send({action:'availability',personId:p.id})}>{p.available?'Mark unavailable':'Mark available'}</button>}</div>)}
            {state.people.some(p=>!p.telegramStopped) && <button className="text-button" onClick={()=>go('assign')}>Review loads →</button>}
          </article></div>}
          {page==='assign' && <>
            {base && <TelegramOffers {...{state,send,busy,go}}/>}
            <Assign {...{state,send,busy,go}}/>
          </>}
          {page==='map' && <ShelterMap initialNode={mapFocus} custom points={state.points} requests={state.requests.filter(r=>!r.cancelled)} assignments={rows} connected={!offline} onAdd={add}
            archived={state.requests.filter(r=>r.archived)} onRemove={row=>send({action:'archive',id:row.id})}
            onRestore={row=>send({action:'restore',id:row.id})} onSelectShelter={r=>add('request',r)} onNavigate={go}/>}
          {page==='trips' && <>
            <div className="drive-row"><h2>Trips</h2>{!state.closed&&<button className="button primary" onClick={()=>go('assign')}>Assign a trip</button>}</div>
            <TripBoard {...{state,send,busy,link}}/>
          </>}
          {page==='report' && <DriveReport {...{state,send,busy}}/>}
        </>}
      </>}
    </div>
  </main>;
}

function useMemoTrips(state) {
  return useMemo(()=>state?.trips.filter(t=>!['DECLINED','RETURNED'].includes(t.status)).map(t=>({...t,
    status:({ASSIGNED:'ASSIGNED',CLAIMED:'CLAIMED',PICKED_UP:'PICKED_UP',DELIVERED:'DELIVERED',RECEIVED:'DELIVERED'})[t.status],
    receivedQuantity:t.received
  }))||[],[state?.id,state?.version]);
}
