import {useEffect, useRef, useState} from 'react';
import {mappedMatches, readPin} from './searchPins.js';
import './AddressSearch.css';

async function expand(url) {
  const local = new URLSearchParams(location.search).get('mode') === 'local';
  const base = local ? '' : (import.meta.env.VITE_API_BASE || '').replace(/\/$/,'');
  const response = await fetch(base+'/drives', {
    method:'POST', headers:{'Content-Type':'application/json'}, redirect:'error',
    referrerPolicy:'no-referrer', body:JSON.stringify({action:'expand',url})
  });
  if (!response.ok) throw Error();
  return (await response.json()).url;
}

export default function AddressSearch({shelters=[], onChoose, resolve=expand}) {
  const [text,setText] = useState('');
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const ticket = useRef(0);
  useEffect(()=>()=>{ ticket.current++; },[]);
  const query = text.trim();
  const pin = /^(?:https?:|www\.|maps\.|goo\.gl\/|[+-]?[\d.]+\s*,\s*[+-]?[\d.]+$)/i.test(query);
  const matches = !pin && query ? mappedMatches(shelters, query) : [];

  function change(value) {
    ticket.current++;
    setText(value);
    setError('');
    setBusy(false);
  }

  async function submit(event) {
    event.preventDefault();
    if (!pin || busy) return;
    const current = ++ticket.current;
    setBusy(true);
    setError('');
    try {
      const result = await readPin(query, resolve);
      if (current === ticket.current) {
        change('');
        onChoose(result);
      }
    } catch (e) {
      if (current === ticket.current) {
        setBusy(false);
        setError(e.message);
      }
    }
  }

  return <form className="address-search" role="search" aria-label="Find a map pin" onSubmit={submit}>
    <input type="search" value={text} onChange={event=>change(event.target.value)}
      placeholder="Address, landmark or Maps link" autoComplete="off" maxLength={2048}
      aria-label="Search Delhi shelters or paste a Google Maps link or coordinates" />
    {pin && <button className="button primary small" disabled={busy} type="submit">
      {busy ? 'Finding pin…' : 'Show pin on map'}
    </button>}
    {error && <span role="alert">{error}</span>}
    {query && !pin && <>
      <div>
        <a href={'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent(query)}
          target="_blank" rel="noreferrer">Find on Google Maps ↗</a>
        <span>Choose Share → Copy link and paste it above.</span>
      </div>
      <span role="status">{matches.length ? matches.length+' mapped Delhi shelters' : 'No mapped Delhi shelters match.'}</span>
      {matches.length>0 && <div className="address-results">
        {matches.map(({id,name,address,latitude,longitude})=>
          <button className="atlas-row" key={id} type="button" onClick={()=>{
            change('');
            onChoose({id,name,address,latitude,longitude});
          }}>
            <strong>{name}</strong>
            <span>#{id} · {address}</span>
          </button>)}
      </div>}
    </>}
  </form>;
}
