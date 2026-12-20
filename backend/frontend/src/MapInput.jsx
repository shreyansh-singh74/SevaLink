import { useEffect, useRef, useState } from 'react';
import 'maplibre-gl/dist/maplibre-gl.css';
import { coordinates, fallback, parseMap, pinURL } from './googleMaps';
import './MapInput.css';
import { nearby } from './landmarks';

const display = p => p?.googleUrl || (coordinates(p?.latitude+','+p?.longitude) ? p.latitude+', '+p.longitude : '');

function Preview({point, move, onLandmark}) {
  const host = useRef(null);
  const callback = useRef(move);
  callback.current = move;
  const [failed,setFailed] = useState(false);
  const {latitude,longitude} = point;
  useEffect(() => {
    let map, observer, cancelled = false;
    setFailed(false);
    const fail = () => {if (!cancelled) setFailed(true);};
    import('maplibre-gl').then(({default:lib}) => {
      if (cancelled) return;
      map = new lib.Map({container:host.current,style:'https://tiles.openfreemap.org/styles/liberty',
        center:[longitude,latitude],zoom:17,scrollZoom:false,renderWorldCopies:false});
      map.addControl(new lib.NavigationControl({showCompass:false}));
      const marker = new lib.Marker({color:'#174e3b',draggable:true})
        .setLngLat([longitude,latitude]).addTo(map);
      marker.on('dragend',()=>{
        const {lat,lng}=marker.getLngLat();
        callback.current({latitude:+lat.toFixed(6),longitude:+lng.toFixed(6)});
      });
      observer = new ResizeObserver(()=>map.resize());
      observer.observe(host.current);
      map.on('error',e=>{if (!e.sourceId && !map.isStyleLoaded()) fail();});
      map.once('idle',()=>{
        if (cancelled || !onLandmark || !map.getSource('openmaptiles')) return;
        const [place] = nearby([longitude,latitude],map.querySourceFeatures('openmaptiles',{sourceLayer:'poi'}));
        if (place && place.meters <= 100) onLandmark('Near '+place.name);
      });
      map.on('load',()=>{if (!cancelled) setFailed(false);});
    }).catch(fail);
    return ()=>{cancelled=true;observer?.disconnect();map?.remove();};
  },[latitude,longitude]);
  return <>
    <div ref={host} className="pin-preview" hidden={failed}/>
    <div className="pin-caption">
      <span>{latitude}, {longitude}</span>
      <a href={pinURL(point)} target="_blank" rel="noopener noreferrer">Open in Google Maps ↗</a>
    </div>
    <small>{failed ? 'Preview unavailable. Confirm the pin in Google Maps.' : 'Check the entrance. Drag the pin to change the shared destination.'}</small>
  </>;
}

export default function MapInput({value,onChange,resolve,onLandmark}) {
  const [text,setText] = useState(()=>display(value));
  const [error,setError] = useState('');
  const [short,setShort] = useState('');
  const [busy,setBusy] = useState(false);
  const input = useRef(null);
  const version = useRef(0);
  const previous = useRef(display(value));
  const external = display(value);
  useEffect(()=>{
    if (external !== previous.current) {
      previous.current = external;
      version.current++;
      setText(external); setShort(''); setError(''); setBusy(false);
    }
  },[external]);
  useEffect(()=>()=>{version.current++;},[]);
  function emit(point) {
    previous.current = display(point);
    onChange(point);
  }
  function update(raw,complete=false) {
    version.current++;
    setText(raw); setBusy(false); setShort(''); setError('');
    if (!raw.trim()) return emit(null);
    try {
      const point = parseMap(raw);
      if (point.short) {
        if (complete || !resolve) throw Error(fallback);
        setShort(point.short);
        emit(null);
      } else emit(point);
    } catch (e) {
      setError(e.message);
      emit(null);
    }
  }
  async function expand() {
    const ticket = ++version.current;
    setBusy(true);setError('');
    try {
      const url = await resolve(short);
      if (version.current === ticket) update(url,true);
    } catch {
      if (version.current===ticket) setError('Could not open the short link. '+fallback);
    } finally {
      if (version.current===ticket) setBusy(false);
    }
  }
  const valid = !!coordinates(value?.latitude+','+value?.longitude);
  useEffect(()=>{
    input.current?.setCustomValidity(valid ? '' : short ? 'Resolve this Google Maps link first.' : error || 'Provide a pin.');
  },[valid,short,error]);
  return <div className="pin-input">
    <label className="field">Google Maps link or latitude, longitude
      <input ref={input} type="text" value={text} autoComplete="off" required spellCheck={false}
        onChange={e=>update(e.target.value)} aria-invalid={!!error}
        onKeyDown={e=>{if (e.key==='Enter') {e.preventDefault(); if(short && !busy) expand();}}}
        placeholder="Paste a place link or 28.6432, 77.2314" />
    </label>
    {short && <button type="button" className="button secondary" onClick={expand} disabled={busy}>
      {busy?'Finding pin…':'Resolve Google Maps link'}
    </button>}
    {error && <small role="alert">{error}</small>}
    {!valid && !error && !short && <small>In Google Maps choose Share → Copy link. Choose a place or a dropped pin.</small>}
    {valid && <Preview point={value} onLandmark={onLandmark} move={p=>update(display(p))} />}
  </div>;
}
