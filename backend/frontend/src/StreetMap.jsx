import {useEffect, useRef, useState} from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {hasPoint, linkedBounds} from './driveMap';

const position = p => [p.latitude, p.longitude];
const reverse = ([x,y]) => [y,x];
const pin = ({lat,lng}) => ({latitude:+lat.toFixed(6),longitude:+lng.toFixed(6)});

// Keep selection and placement in ShelterMap when switching away from WebGL.
export default function StreetMap({bounds,drive,network,nodeKey,onNode,rows,fullCity,selected,onPick,
  placing,draft,setDraft,onDrop,onReset,hiddenPanel,onToggle,onRetry}) {
  const host = useRef(null);
  const [map,setMap] = useState(null);
  const [offline,setOffline] = useState(false);
  const [overview,setOverview] = useState(false);
  const focus = draft || (drive ? network.index.get(nodeKey) : selected);
  const lat = focus?.latitude, lng = focus?.longitude;
  useEffect(()=>{
    const view = L.map(host.current,{zoomControl:false,maxZoom:19}).fitBounds(bounds.map(reverse));
    L.control.zoom({position:'topright'}).addTo(view);
    const streets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
      maxZoom:19, attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    });
    streets.on('load',()=>setOffline(!host.current?.querySelector('.leaflet-tile-loaded'))).addTo(view);
    const controller = new AbortController();
    fetch('/data/delhi-boundary.geojson',{signal:controller.signal})
      .then(r=>r.json()).then(data=>{
        if (!controller.signal.aborted) L.geoJSON(data,{interactive:false,color:'#2752ac',weight:2,fillOpacity:.04}).addTo(view);
      }).catch(()=>{ /* The outline is optional. */ });
    const resize = new ResizeObserver(()=>view.invalidateSize());
    resize.observe(host.current);
    setMap(view);
    return ()=>{controller.abort();resize.disconnect();streets.off('load');view.remove();};
  },[bounds]);

  useEffect(()=>{
    if (!map) return;
    setOverview(false);
    if (hasPoint({latitude:lat,longitude:lng})) map.setView([lat,lng],18,{animate:false});
    else if (!placing) {
      const matches = rows.filter(hasPoint).map(position);
      map.fitBounds(fullCity || !matches.length ? bounds.map(reverse) : matches,{padding:[24,24],maxZoom:15,animate:false});
    }
  },[map,lat,lng,placing,rows,fullCity,bounds,nodeKey,selected?.id]);

  useEffect(()=>{
    if (!map) return;
    const layers = L.layerGroup().addTo(map);
    const move = p => setDraft(old=>({...old,...pin(p),googleUrl:''}));
    const drop = e => {
      if (!drive || nodeKey || !onDrop) return;
      if (placing) move(e.latlng);
      else onDrop(pin(e.latlng));
    };
    map.on('click',drop);
    if (drive) L.geoJSON(network.routes,{interactive:false,color:'#534dc6',dashArray:'7 5'}).addTo(layers);
    for (const row of (drive ? network.nodes : rows).filter(hasPoint)) {
      const active = drive ? nodeKey===row.key : selected?.id===row.id;
      const pickup = row.kind==='point';
      const marker = drive ? L.marker(position(row),{
        icon:L.divIcon({className:'node-pin '+row.kind,html:pickup?'P':'D',iconSize:[29,29],iconAnchor:[14,pickup?29:0]}),
        title:row.name,interactive:!placing,keyboard:!placing,zIndexOffset:active?1000:0,
      }) : L.circleMarker(position(row),{radius:active?10:6,color:'#fff',weight:2,fillColor:active?'#075f61':'#304dc0',fillOpacity:1,bubblingMouseEvents:false});
      const label = document.createElement('span');
      label.textContent = row.name;
      marker.bindTooltip(label).on('click',()=>drive?onNode(row.key):onPick(row)).addTo(layers);
      if (drive) marker.getElement().setAttribute('aria-pressed',String(active));
    }
    if (hasPoint(draft)) L.marker(position(draft),{draggable:true,
      icon:L.divIcon({className:'node-pin '+placing,html:'+',iconSize:[29,29]})
    }).on('dragend',e=>move(e.target.getLatLng())).addTo(layers);
    return ()=>{map.off('click',drop);layers.remove();};
  },[map,network,drive,nodeKey,rows,selected,onNode,onPick,onDrop,placing,draft,setDraft]);

  const connections = map && drive && linkedBounds(network,nodeKey);
  return <div className="city-view">
    <div className="city-canvas" style={{zIndex:0}} ref={host}/>
    <div className="city-float">
      <button type="button" aria-expanded={!hiddenPanel} onClick={onToggle}>{hiddenPanel?'Show panel':'Hide panel'}</button>
      {connections && <button onClick={()=>{
        if (overview) map.setView([lat,lng],18);
        else map.fitBounds(connections.map(reverse),{padding:[42,42],maxZoom:16});
        setOverview(!overview);
      }}>{overview?'Building view':'Connections'}</button>}
      <button disabled={!map} onClick={()=>{onReset();map.fitBounds(bounds.map(reverse));}}>All Delhi</button>
      <button onClick={onRetry}>Retry detailed map</button>
    </div>
    {offline && <p role="status" className="city-message" style={{top:'auto',bottom:20}}>Street tiles unavailable. Showing saved locations.</p>}
  </div>;
}
