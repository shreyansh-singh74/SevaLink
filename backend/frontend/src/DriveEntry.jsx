import { useState } from 'react';
import MapInput from './MapInput';
import { hasPoint } from './driveMap';
import './DriveEntry.css';

function delhiDate(value) {
  if (!value || !Number.isFinite(Date.parse(value))) return '';
  return new Date(Date.parse(value) + 330 * 60000).toISOString().slice(0,16);
}

const headings = { point:'Add pickup point', person:'Add a team member', request:'Add a delivery request', update:'Edit shelter request' };

export default function DriveEntry({kind,seed,send,cancel,resolve,busy,coordinator,coordinatorContact}) {
  const person = kind === 'person';
  const editing = kind === 'update';
  const request = kind === 'request';
  const place = request || kind === 'point';
  const [pin,setPin] = useState(()=>hasPoint(seed) ? seed : null);
  const [quantity,setQuantity] = useState(()=>String(seed?.quantity ?? ''));
  const [landmark,setLandmark] = useState('');
  const [deadline,setDeadline] = useState(()=>delhiDate(Date.parse(seed?.receivingUntil)>Date.now()
    ? seed.receivingUntil : new Date(Date.now()+24*3600000).toISOString()));
  const pinText = hasPoint(pin) ? pin.latitude.toFixed(5)+', '+pin.longitude.toFixed(5) : '';
  const pinName = pin?.name || ((request ? 'Shelter' : 'Pickup')+' · '+pinText);
  const directions = pin?.address || pin?.location || landmark || pinText;
  const [name,setName] = useState(seed?.name || '');
  const [error,setError] = useState('');
  const retiring = editing && quantity !== '' && Number(quantity) === 0;

  const minimum = Number(seed?.allocatedQuantity || 0);

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setError('');
    const fields = new FormData(event.currentTarget);
    const text = key => String(fields.get(key) || '').trim();
    const body = { action:kind };
    if (editing) {
      body.requestId = seed.id;
      if (Number(quantity)<minimum) return setError('Release uncollected loads before reducing this request below '+minimum+'.');
    } else {
      body.name = person ? name.trim() : (text('placeName') || pinName).slice(0,120);
      body.contact = text('contact') || coordinatorContact;
    }
    if (person) {
      body.kind = text('kind');
      body.capacity = Number(text('capacity'));
    } else {
      body.quantity = Number(quantity);
    }
    if (place) {
      if (!hasPoint(pin)) return setError('Set a pickup or delivery pin before saving.');
      body.location = (text('location') || directions).slice(0,240);
      body.latitude = pin.latitude;
      body.longitude = pin.longitude;
      body.googleUrl = pin.googleUrl || '';
    }
    if (request) body.priority = text('priority');
    if ((request || editing) && !retiring) {
      body.minimumLoad = Number(text('minimumLoad'));
      const date = new Date(deadline+'+05:30');
      if (!(date.getTime()>Date.now())) return setError('Choose a future deadline under Delivery options.');
      body.confirmed = true;
      body.receivingUntil = date.toISOString();
      body.confirmedBy = coordinator || 'Coordinator';
    }
    try {
      await send(body);
    } catch (failure) {
      setError(failure.message || 'Could not save. Please try again.');
    }
  }

  return <form className="panel drive-entry" onSubmit={submit} aria-label={headings[kind]}>
    <h2>{headings[kind]}</h2>
    {editing && <p><strong>{seed.name}</strong> · {minimum} blankets already allocated. Enter zero to cancel a request with no allocated stock.</p>}
    <div className="entry-columns">
      {place && <MapInput value={pin} resolve={resolve} onLandmark={setLandmark} onChange={p=>{
        setPin(p);
        setLandmark('');
        setError('');
      }}/>}
      {person && <>
        <label className="field">Display name
          <input required value={name} onChange={e=>setName(e.target.value)} maxLength={60} />
        </label>
        <label className="field">Contact
          <input required name="contact" maxLength={100} placeholder="Phone or agreed chat handle" />
        </label>
      </>}
      {person ? <>
        <label className="field">Role
          <select name="kind"><option>Volunteer</option><option>Distributor</option></select>
        </label>
        <label className="field">Carrying capacity in blankets
          <input name="capacity" required type="number" min="1" max="100000" step="1" />
        </label>
      </> : <label className="field">{kind==='point' ? 'Usable blankets in stock' : 'Total blankets needed'}
        <input required type="number" min={editing ? 0 : 1} max="100000" step="1" value={quantity} onChange={e=>{setQuantity(e.target.value);setError('');}} />
      </label>}
      {place && pinText && <div className="entry-pin">
        <strong>{pinName}</strong>
        {directions!==pinName && directions!==pinText && <span>{directions}</span>}
      </div>}
    </div>
    {!person && !retiring && <details className="entry-options">
      <summary>{request || editing ? 'Delivery options' : 'Pickup details'}
        {(request || editing) && deadline && ' · Receive by '+deadline.replace('T',' ')+' IST'}
      </summary>
      <div className="entry-columns">
        {place && <>
          <label className="field">Location name
            <input name="placeName" maxLength={120} placeholder={pinName}/>
          </label>
          <label className="field">Contact
            <input name="contact" maxLength={100} placeholder={coordinatorContact}/>
          </label>
          <label className="field">Directions
            <input name="location" maxLength={240} placeholder={directions || 'Entrance or landmark'}/>
          </label>
        </>}
        {request && <label className="field">Priority
          <select name="priority" defaultValue="MEDIUM"><option value="MEDIUM">Medium</option><option value="HIGH">High</option><option value="CRITICAL">Critical</option></select>
        </label>}
        {(request || editing) && <>
          <label className="field">Minimum blankets per delivery
            <input required name="minimumLoad" type="number" min="1" max={Number(quantity)||100000} step="1" defaultValue={seed?.minimumLoad || 1} />
          </label>
          <label className="field">Receive until (IST)
            <input type="datetime-local" required value={deadline} onChange={e=>setDeadline(e.target.value)}/>
          </label>
        </>}
      </div>
    </details>}
    {place && <p>Volunteers will see the pin and {coordinatorContact ? 'your contact unless you add another.' : 'the pickup contact.'}</p>}
    {retiring && <p role="status">This will retire the request. Release uncollected trips before cancelling it.</p>}
    {error && <p role="alert">{error}</p>}
    <div className="entry-actions">
      <button type="button" className="button secondary" disabled={busy} onClick={cancel}>Cancel</button>
      <button type="submit" className="button primary" disabled={busy}>
        {busy ? 'Saving…' : retiring ? 'Retire request' : person ? 'Add team member' : kind==='point' ? 'Add pickup point' : editing ? 'Save changes' : 'Add shelter request'}
      </button>
    </div>
  </form>;
}
