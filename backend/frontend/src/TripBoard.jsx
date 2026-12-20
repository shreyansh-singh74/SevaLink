import {useState} from 'react';
import {pinURL} from './googleMaps';
import './TripBoard.css';

const activeStates = ['ASSIGNED','CLAIMED','PICKED_UP'];
const stages = {
  ASSIGNED:'Awaiting acceptance',CLAIMED:'Accepted',PICKED_UP:'In transit',DELIVERED:'Awaiting shelter count',
  RECEIVED:'Received',RETURNED:'Returned',DECLINED:'Released'
};
const time = iso => new Date(iso).toLocaleString('en-IN',{
  timeZone:'Asia/Kolkata',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'
}) + ' IST';

function Place({label,place}) {
  return <div>
    <small>{label}</small>
    <p><a href={pinURL(place)} target="_blank" rel="noreferrer">{place.name} ↗</a></p>
    <p>{place.location}</p>
    <p>{place.contact}</p>
  </div>;
}

function PrivateLink({link,person,request}) {
  const [copy,setCopy] = useState('');
  const target = link.role === 'driver' ? person : request;
  return <div className="tb-private">
    <p>Share privately with <b>{target.name}</b> · {target.contact}</p>
    <p>Expires in 24 hours. Anyone with this link can update this trip for this role.</p>
    <div className="tb-buttons">
      <button type="button" className="button primary" onClick={async () => {
        try {await navigator.clipboard.writeText(link.url); setCopy('copied');}
        catch {setCopy('manual');}
      }}>Copy private link</button>
      <a href={link.url} target="_blank" rel="noreferrer">Open trip ↗</a>
      <span role="status">{copy==='copied' && 'Copied'}</span>
    </div>
    {copy==='manual' && <label className="field">Copy this address
      <input readOnly value={link.url} onFocus={e=>e.target.select()} />
    </label>}
  </div>;
}

function TripCard({state,trip,send,busy,link}) {
  const {status,id,quantity,received=0,distributed=0,heldReturn=0,resolved=0} = trip;
  const point = state.points.find(p=>p.id===trip.collectionPointId);
  const request = state.requests.find(r=>r.id===trip.shelterRequestId);
  const person = state.people.find(p=>p.id===trip.personId);
  const before = status==='ASSIGNED'||status==='CLAIMED';
  const moving = status==='PICKED_UP';
  const atSite = status==='RECEIVED';
  const held = received-distributed-heldReturn;
  const missing = atSite ? quantity-received-resolved : 0;
  const stopped = status==='RETURNED'||status==='DECLINED';
  const done = atSite && !held && !missing && !trip.problem;
  const loads = state.trips.filter(t => t.shelterRequestId === request.id &&
    !['DECLINED', 'RETURNED'].includes(t.status));
  const editable = !state.closed && !stopped && !done;
  const late = Date.parse(request.receivingUntil)<=Date.now();
  const overdue = trip.eta && Date.parse(trip.eta)<Date.now();
  const eligible = state.people.filter(p=>p.id!==trip.personId && p.available && !p.telegramStopped &&
    (!p.wholeLoad || !state.trips.some(t=>activeStates.includes(t.status) && t.personId===p.id)) &&
    p.capacity-state.trips.reduce((total,t)=>total+(activeStates.includes(t.status)&&t.personId===p.id?t.quantity:0),0)>=quantity);

  function submit(action,confirmation) {
    return async e=>{
      e.preventDefault();
      if(busy) return;
      const form=e.currentTarget;
      const data=Object.fromEntries(new FormData(form));
      if (data.eta) data.eta=new Date(data.eta+'+05:30').toISOString();
      for(const k of ['received','count']) if(k in data) data[k]=Number(data[k]);
      if(confirmation && !window.confirm(confirmation(data))) return;
      if(await send({action,tripId:id,...data})) form.reset();
    };
  }
  const note=<label className="field">What happened?
    <input name="note" required maxLength={240} placeholder="Who confirmed and what changed" />
  </label>;
  const button=(label,primary=false)=><button className={'button '+(primary?'primary':'secondary')} disabled={busy} type="submit">{label}</button>;
  const amount=(label,name,min,max)=><label className="field">{label}
    <input name={name} type="number" inputMode="numeric" min={min} max={max} step="1" required />
  </label>;
  const create=role=>{
    if(link?.role===role && !window.confirm('Replace the previous private link for this role?')) return;
    send({action:'link',tripId:id,role});
  };

  return <article className="panel tb-card">
    <div className="tb-header">
      <div>
        <small>
          {loads.length > 1 && !stopped && <strong>Load {loads.indexOf(trip)+1} of {loads.length} · </strong>}
          #{id.slice(-6)} · {person.name}
          {trip.deliveredAt && ' · Delivered '+time(trip.deliveredAt)}
        </small>
        <h3>{quantity} blankets · {point.name} → {request.name}</h3>
      </div>
      <b className="tb-stage">{done?'Completed':stages[status]||status}</b>
    </div>
    {editable && (before || moving) && <p>{person.contact} · Receive by {time(request.receivingUntil)}
      {trip.eta && (before || moving) && ' · ETA '+time(trip.eta)}</p>}
    {editable && (before||moving) && (late||overdue) && <p className="tb-alert">
      {late?'Receiving window closed. Contact the site before proceeding.':'Arrival overdue. Check with the driver.'}
    </p>}
    {trip.problem && <p className="tb-alert">Needs help · {trip.problem}</p>}
    {atSite && <>
      <p>{received} received · {distributed} handed out · {held} held at site</p>
      {(resolved>0 || heldReturn>0) && <p>{(trip.returned||0)+heldReturn} returned · {trip.lost||0} lost · {trip.damaged||0} damaged</p>}
      {missing>0 && <p className="tb-alert">{missing} missing at receipt. Verify where these blankets went before replacing them.</p>}
    </>}
    {editable && (status==='DELIVERED' || held>0) && <div className="tb-count" key={'counts-'+trip.version}>
        {status==='DELIVERED' && <p>Ask the shelter how many blankets arrived. Enter their count here or send them a receiving link below.</p>}
        {status==='DELIVERED' && <form onSubmit={submit('receive',d=>'Confirm '+d.received+' received out of '+quantity+'?')}>
          {amount('Shelter received (out of '+quantity+')','received',0,quantity)}
          {button('Save shelter count',true)}
        </form>}
        {atSite && held>0 && <form onSubmit={submit('handout',d=>'Add '+d.count+' to the previous '+distributed+' handed out?')}>
          {amount('Handed out now (up to '+held+')','count',1,held)}
          {button('Record handout',true)}
        </form>}
    </div>}
    {editable && (before || moving) && !person.telegram &&
      <button type="button" disabled={busy} className="button primary" onClick={()=>create('driver')}>Create volunteer link</button>}
    {editable && (!atSite || held>0) && <details>
      <summary>Optional private links</summary>
      <div className="tb-buttons">
        {(before||moving) && person.telegram && <button type="button" disabled={busy} className="button secondary" onClick={()=>create('driver')}>Create backup link</button>}
        <button type="button" disabled={busy} className="button secondary" onClick={()=>create('receiver')}>Create receiving link</button>
      </div>
      <small>New links replace earlier links for the same role.</small>
    </details>}
    {editable && link && <PrivateLink key={link.url} {...{link,person,request}} />}
    <details>
      <summary>Route and contacts</summary>
      <div className="tb-route"><Place label="Pickup" place={point}/><Place label="Delivery" place={request}/></div>
    </details>
    {editable && <div key={'actions-'+trip.version}>
      {trip.problem && <details open><summary>Resolve incident</summary>
        <form onSubmit={submit('resolve')}>{note}{button('Mark resolved')}</form>
      </details>}
      {missing>0 && <details open><summary>Reconcile missing blankets</summary>
        <form onSubmit={submit('reconcile',d=>'Record '+d.count+' as '+d.how+'?')}>
          <label className="field">Outcome<select name="how" required defaultValue="">
            <option value="" disabled>Select verified outcome</option>
            <option value="found">Found at destination</option>
            <option value="returned">Physically returned to pickup</option>
            <option value="lost">Lost</option><option value="damaged">Damaged</option>
          </select></label>
          {amount('Quantity out of '+missing,'count',1,missing)}
          {note}
          <small>Found blankets increase the site count. Other outcomes reopen demand. Only verified returns increase pickup stock.</small>
          {button('Record outcome',true)}
        </form>
      </details>}
      {(before||moving) && <details>
        <summary>Record a phone or in-person update</summary>
        <p>Check the trip number and confirm the change with the person responsible. This entry will be attributed to you.</p>
        {status==='ASSIGNED' && <form onSubmit={submit('accept')}>
          <label className="field">Expected arrival at destination (IST)<input type="datetime-local" name="eta" required /></label>
          {button('Record acceptance',true)}
        </form>}
        {status==='CLAIMED' && <form onSubmit={submit('collect',()=>quantity+' collected from '+point.name+'?')}>{button('Record collection',true)}</form>}
        {moving && <form onSubmit={submit('deliver',()=>quantity+' handed over at '+request.name+'?')}>{button('Record delivery report',true)}</form>}
      </details>}
      {(before||moving||held>0) && <details>
        <summary>{before?'No-show or problem':moving?'Transfer, return or report a problem':'Return leftover blankets'}</summary>
        {(before||moving) && !trip.problem && <form onSubmit={submit('problem')}>{note}{button('Report problem')}</form>}
        {before && <form onSubmit={submit('decline',()=> 'Release '+quantity+' uncollected blankets and reopen the request?')}>
          <small>Confirm nothing was collected. After release, assign a new trip from the plan.</small>
          {button('Release uncollected load')}
        </form>}
        {moving && (eligible.length ? <form onSubmit={submit('transfer',()=> 'Confirm physical handoff to the replacement volunteer?')}>
          <label className="field">New person holding this load<select name="personId" required defaultValue="">
            <option value="" disabled>Select a replacement</option>
            {eligible.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
          {note}
          <small>After transfer, create a new volunteer link. The old one stops working.</small>
          {button('Confirm transfer')}
        </form> : <p>No replacement has sufficient available capacity.</p>)}
        {(moving||held>0) && <form onSubmit={submit('return',()=> 'Confirm all '+(moving?quantity:held)+' blankets are physically back at '+point.name+'?')}>
          <small>Reopen demand only after the pickup point confirms the return.</small>
          {note}{button('Return all '+(moving?quantity:held)+' to pickup')}
        </form>}
      </details>}
    </div>}
  </article>;
}

export default function TripBoard({state,send,busy,link}) {
  if(!state.trips.length) return <p>{state.broadcast?'Claimed trips will appear here.':'No trips yet. Open Assign to offer a load.'}</p>;
  const trips = [...state.trips].reverse();
  const active = trips.filter(trip => activeStates.includes(trip.status));
  const delivered = trips.filter(trip => ['DELIVERED','RECEIVED'].includes(trip.status));
  const history = trips.filter(trip => ['RETURNED','DECLINED'].includes(trip.status));
  const card = trip => <TripCard key={trip.id} {...{state,trip,send,busy}}
    link={link?.tripId===trip.id ? link : null} />;
  return <div className="tb-list">
    <h3>Active trips ({active.length})</h3>
    {active.map(card)}
    {delivered.length>0 && <>
      <h3>Completed deliveries ({delivered.length})</h3>
      {delivered.map(card)}
    </>}
    {history.length>0 && <details>
      <summary>Released and returned loads ({history.length})</summary>
      <div className="tb-list">{history.map(card)}</div>
    </details>}
  </div>;
}
