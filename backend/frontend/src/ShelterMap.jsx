import StreetMap from './StreetMap';
import AddressSearch from './AddressSearch';
import { atPin, nearby } from './landmarks';
import { driveNetwork, coords, hasPoint, linkedBounds } from './driveMap';
import { DriveIndex, DriveOverlay } from './DriveNodes';
import { ShareLocation } from "./SharePickup";
import { useEffect, useMemo, useRef, useState } from 'react';
import 'maplibre-gl/dist/maplibre-gl.css';
import './ShelterMap.css';

const DELHI = [[76.83, 28.40], [77.36, 28.89]];
const EMPTY = [];
const blank = {type:'FeatureCollection', features:[]};

function showShelters(map, rows, fullCity) {
  const located = rows.filter(hasPoint);
  map.getSource('shelters').setData({
    type: 'FeatureCollection',
    features: located.map(s => ({
      type: 'Feature', properties: { id: String(s.id) },
      geometry: { type: 'Point', coordinates: coords(s) },
    })),
  });
  if (!located.length && !fullCity) return;
  const bounds = fullCity ? DELHI : [
    [Math.min(...located.map(s => s.longitude)), Math.min(...located.map(s => s.latitude))],
    [Math.max(...located.map(s => s.longitude)), Math.max(...located.map(s => s.latitude))],
  ];
  map.fitBounds(bounds, { padding: 38, maxZoom: 15, duration: 380 });
}

function drawLayers(map) {
  for (const [layer, color] of Object.entries({
    background: '#f7f4e9', park: '#c4dabe', landcover_wood: '#a7c994',
    landuse_residential: '#e9e6da', building: '#d8d6c9', water: '#92c6d5', waterway: '#7db5c6',
  })) {
    const type = map.getLayer(layer)?.type;
    if (type) map.setPaintProperty(layer, type + '-color', color);
  }
  // Keep footprints legible in plan view, with roof outlines and street labels.
  if (map.getLayer('building-3d')) map.setLayoutProperty('building-3d','visibility','none');
  const firstLabel = map.getStyle().layers.find(layer => layer.type === 'symbol')?.id;
  map.addLayer({id:'roofs',type:'fill',source:'openmaptiles','source-layer':'building',minzoom:14,
    paint:{'fill-color':'#d7ccbb','fill-outline-color':'#968772','fill-opacity':0.85}},firstLabel);
  map.addSource('pin-roof',{type:'geojson',data:blank});
  map.addLayer({id:'pin-roof',type:'fill',source:'pin-roof',minzoom:16,
    paint:{'fill-color':'#ffba42','fill-opacity':0.7}},firstLabel);
  map.addLayer({id:'pin-edge',type:'line',source:'pin-roof',minzoom:16,
    paint:{'line-color':'#994600','line-width':2}},firstLabel);
  map.addLayer({id:'house-numbers',type:'symbol',source:'openmaptiles','source-layer':'housenumber',minzoom:18,
    layout:{'text-field':['get','housenumber'],'text-size':11,'text-font':['Noto Sans Regular']},
    paint:{'text-color':'#44382e','text-halo-width':1,'text-halo-color':'#fff'}});
  map.addSource('delhi', {type:'geojson', data:'/data/delhi-boundary.geojson'});
  map.addLayer({id:'delhi-tint', type:'fill', source:'delhi',
    paint:{'fill-color':'#35b58c','fill-opacity':['interpolate',['linear'],['zoom'],10,0.18,15,0]}}, firstLabel);
  map.addLayer({id:'delhi-border', type:'line', source:'delhi',
    paint:{'line-color':'#16775c','line-width':2,'line-opacity':0.88}}, firstLabel);
  map.addSource('connections', {type:'geojson',data:blank});
  map.addLayer({id:'connections',type:'line',source:'connections',
    paint:{'line-color':'#653db5','line-width':3,'line-dasharray':[2,1.3]}});
  map.addSource('shelters', {
    type: 'geojson', data: { type: 'FeatureCollection', features: [] },
    cluster: true, clusterRadius: 43, clusterMaxZoom: 16,
  });
  map.addLayer({
    id: 'groups', type: 'circle', source: 'shelters', filter: ['has', 'point_count'],
    paint: {
      'circle-color': '#192b61', 'circle-stroke-color': '#90e4dc', 'circle-stroke-width': 3,
      'circle-radius': ['step', ['number', ['get', 'point_count'], 1], 14, 10, 18, 50, 23],
    },
  });
  map.addLayer({
    id: 'numbers', type: 'symbol', source: 'shelters', filter: ['has', 'point_count'],
    layout: {
      'text-field': ['get', 'point_count_abbreviated'], 'text-size': 13,
      'text-font': ['Noto Sans Bold'], 'text-allow-overlap': true,
    },
    paint: { 'text-color': '#ffffff' },
  });
  map.addLayer({
    id: 'individual', type: 'circle', source: 'shelters', filter: ['!', ['has', 'point_count']],
    paint: {
      'circle-radius': 7, 'circle-color': '#4a56cd',
      'circle-stroke-color': '#fff', 'circle-stroke-width': 2,
    },
  });
  map.on('click', 'groups', async event => {
    const group = event.features[0];
    // Filtering can replace a cluster while the worker prepares its zoom.
    const zoom = await map.getSource('shelters').getClusterExpansionZoom(group.properties.cluster_id).catch(() => null);
    if (zoom == null) return;
    map.easeTo({ center: group.geometry.coordinates, zoom: zoom + 0.2 });
  });
  for (const layer of ['groups', 'individual']) {
    map.on('mouseenter', layer, () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', layer, () => { map.getCanvas().style.cursor = ''; });
  }
}

function CityView(props) {
  const [fallback,setFallback] = useState(false);
  return fallback
    ? <StreetMap {...props} bounds={DELHI} onRetry={()=>setFallback(false)} />
    : <VectorMap {...props} onFailure={setFallback} />;
}

function VectorMap({ onFailure, rows, fullCity, selected, onPick, onReset, network, drive, nodeKey, onNode, placing, draft, setDraft, setDetails, onToggle, hiddenPanel, onDrop }) {
  const host = useRef(null);
  const [view, setView] = useState(null);
  const [overview, setOverview] = useState(false);
  useEffect(() => {
    let stopped = false;
    let map, observer, ready = false;
    const fail = error => {
      if (stopped) return;
      console.warn('Switching to street map', error);
      setDetails(null);
      onFailure(true);
    };
    const timeout = setTimeout(()=>fail('Map loading timed out'), 10000);
    import('maplibre-gl').then(({ default: lib }) => {
      if (stopped) return;
      map = new lib.Map({
        container: host.current, style: 'https://tiles.openfreemap.org/styles/liberty',
        bounds: DELHI, fitBoundsOptions: { padding: 38 }, renderWorldCopies: false,
        cooperativeGestures: false, attributionControl: { compact: true },
      });
      observer = new ResizeObserver(() => map.resize());
      observer.observe(host.current);
      map.addControl(new lib.NavigationControl({ showCompass: false }));
      map.addControl(new lib.FullscreenControl({container:host.current.closest('.shelter-atlas')}));
      map.addControl(new lib.ScaleControl(), 'bottom-left');
      map.on('webglcontextlost', fail);
      map.on('error', event => {
        if (!ready && (!event.sourceId || event.sourceId==='openmaptiles')) fail(event.error);
      });
      map.on('load', () => {
        if (stopped) return;
        clearTimeout(timeout);
        try { drawLayers(map); } catch (error) { fail(error); return; }
        ready = true;
        setView({ map, lib });
      });
    }).catch(fail);
    return () => { stopped = true; clearTimeout(timeout); observer?.disconnect(); map?.remove(); };
  }, [onFailure,setDetails]);

  useEffect(() => {
    if (!view) return;
    const { map } = view;
    if (drive) {
      map.getSource('shelters').setData(blank);
      if (!placing) map.fitBounds(DELHI, {padding:38, duration:380});
      return;
    }
    showShelters(map, rows, fullCity);
    const pick = event => {
      const id = event.features[0].properties.id;
      const row = rows.find(s => String(s.id) === id);
      if (row) onPick(row);
    };
    map.on('click', 'individual', pick);
    return () => { map.off('click', 'individual', pick); };
  }, [view, rows, fullCity, onPick, drive, placing]);

  useEffect(() => {
    if (!view || !selected || !hasPoint(selected)) return;
    const { map, lib } = view;
    const marker = new lib.Marker({ color: '#a73316' }).setLngLat(coords(selected)).addTo(map);
    map.easeTo({ center: coords(selected), zoom: 18.5, duration: 550 });
    return () => marker.remove();
  }, [view, selected]);

  const active = drive ? network.index.get(nodeKey) : selected;
  const focus = draft || active;
  const lat = focus?.latitude, lng = focus?.longitude;
  const focusId = drive ? nodeKey : selected?.id;
  useEffect(() => { setOverview(false); },[focusId,placing,drive]);
  const lastFocus = useRef('');
  useEffect(() => {
    if (!view || !drive || !nodeKey) { lastFocus.current = ''; return; }
    const key = nodeKey + ':' + overview;
    if (lastFocus.current === key) return;
    const bounds = linkedBounds(network,nodeKey);
    if (!bounds) return;
    lastFocus.current = key;
    if (overview) view.map.fitBounds(bounds,{padding:62,maxZoom:16,duration:420});
    else view.map.easeTo({center:coords(active),zoom:18.5,duration:550});
  }, [view,drive,nodeKey,network,overview,active]);

  useEffect(() => {
    setDetails(null);
    if (!view || !hasPoint({latitude:lat,longitude:lng})) return;
    const {map} = view;
    const position = [lng,lat];
    const source = map.getSource('pin-roof');
    let last = '';
    function inspect() {
      if (map.getZoom() < 16 || !map.getBounds().contains(position)) {
        if (last) { source.setData(blank); setDetails(null); last = ''; }
        return;
      }
      const roof = atPin(position,map.queryRenderedFeatures(map.project(position),{layers:['roofs']}));
      const places = nearby(position,map.querySourceFeatures('openmaptiles',{sourceLayer:'poi'}));
      const signature = JSON.stringify([roof,places]);
      if (signature === last) return;
      last = signature;
      source.setData(roof || blank);
      setDetails({roof:!!roof,places});
    }
    map.on('idle',inspect);
    if (map.loaded() && !map.isMoving()) inspect();
    return () => {
      map.off('idle',inspect);
      if (map.getStyle()) source.setData(blank);
    };
  },[view,lat,lng,setDetails]);
  useEffect(() => {
    if (!view || !drive || nodeKey || !onDrop) return;
    const { map } = view;
    const drop = ({lngLat}) => {
      const next = {latitude:+lngLat.lat.toFixed(6),longitude:+lngLat.lng.toFixed(6)};
      if (!placing) return onDrop(next);
      setDraft(previous => ({...previous,...next,googleUrl:''}));

    };
    map.on('click', drop);
    map.getCanvas().style.cursor = placing ? 'crosshair' : '';
    return () => { map.off('click',drop); if (map.getCanvas()) map.getCanvas().style.cursor = ''; };
  }, [view, drive, nodeKey, placing, setDraft, onDrop]);
  useEffect(() => {
    if (!view || !hasPoint(draft)) return;
    const map = view.map;
    if (map.getZoom() < 17 || !map.getBounds().contains(coords(draft))) {
      map.easeTo({center:coords(draft),zoom:18.5,duration:450});
    }
    const pin = new view.lib.Marker({draggable:true, color:placing === 'point' ? '#205ab4' : '#b43421'}).setLngLat(coords(draft)).addTo(view.map);
    pin.on('dragend', () => {
      const {lng,lat} = pin.getLngLat();
      setDraft(previous => ({...previous,googleUrl:'',latitude:+lat.toFixed(6),longitude:+lng.toFixed(6)}));
    });
    return () => pin.remove();
  }, [view,draft,placing,setDraft]);

  const message = (!view ? 'Loading Delhi map…' :
    drive ? '' : selected && !hasPoint(selected) ? 'No coordinates for this shelter' :
    !rows.some(hasPoint) ? 'No mapped results' : '');
  return <div className="city-view">
    <div className="city-canvas" ref={host} />
    {drive && <DriveOverlay view={view} network={network} selected={nodeKey} onSelect={onNode} placing={placing} />}
    <div className="city-float">
      <button type="button" aria-expanded={!hiddenPanel} onClick={onToggle}>{hiddenPanel ? 'Show panel' : 'Hide panel'}</button>
      {drive && hasPoint(active) && <button onClick={() => setOverview(v=>!v)}>{overview ? 'Building view' : 'Connections'}</button>}
      {view && <button className="city-overview" type="button" onClick={() => {
      onReset();
      view.map.fitBounds(DELHI, { padding: 38 });
    }}>⌖ &nbsp; All Delhi</button>}
    </div>
    {message && <p className="city-message" role="status">{message}</p>}
  </div>;
}

export default function ShelterMap({ initialNode, archived=EMPTY, onRemove, onRestore, custom, onNavigate, onSelectShelter, points = EMPTY, requests = EMPTY, assignments = EMPTY, connected, onAdd }) {
  const [saving,setSaving] = useState(false);
  const [removed,setRemoved] = useState(null);
  async function changeShelter(row, remove) {
    if (saving) return;
    setSaving(true);
    try {
      if (await (remove ? onRemove : onRestore)(row)) {
        setNodeKey(remove ? null : 'request/'+row.id);
        setRemoved(remove ? row.id : null);
      }
    } finally { setSaving(false); }
  }
  const [details,setDetails] = useState(null);
  const [hiddenPanel,setHiddenPanel] = useState(false);
  const [initialId] = useState(() => new URLSearchParams(window.location.search).get('shelter'));
  const [drive, setDrive] = useState(!!initialNode || !initialId);
  const initialSelection = useRef(initialNode ? null : initialId);
  const [nodeKey, setNodeKey] = useState(initialNode || null);
  const [placing, setPlacing] = useState('');
  const [draft, setDraft] = useState(null);
  const network = useMemo(() => driveNetwork(points,requests,assignments), [points,requests,assignments]);
  useEffect(() => {
    if (nodeKey && !network.index.has(nodeKey)) setNodeKey(null);
  }, [nodeKey, network]);
  function switchView(value, kind = '', seed = null) {
    setHiddenPanel(false);
    initialSelection.current = null;
    setDrive(value);
    setSelected(null);
    setNodeKey(null);
    setPlacing(kind);
    setDraft(seed);
    setQuery('');
    setDistrict('');
  }
  const [directory, setDirectory] = useState(null);
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState(null);
  const [district, setDistrict] = useState('');
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/data/delhi-shelters.json', { signal: controller.signal })
      .then(response => response.json())
      .then(data => {
        if (!Array.isArray(data.shelters)) throw new Error('Invalid directory');
        setDirectory(data);
        if (initialSelection.current) {
          const row = data.shelters.find(s => s.id === initialSelection.current);
          if (row) setSelected(row);
          initialSelection.current = null;
        }
      }).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, []);
  const term = query.trim().toLowerCase();
  const rows = useMemo(() => (directory?.shelters || []).filter(s =>
    (!district || s.district === district) && [s.id, s.name, s.address, s.category, s.district].join(' ').toLowerCase().includes(term)
  ), [directory, term, district]);

  useEffect(() => {
    if (nodeKey || selected || draft) setHiddenPanel(false);
  },[nodeKey, selected, draft]);
  const indexRef = useRef(null);
  useEffect(() => { if (indexRef.current) indexRef.current.scrollTop = 0; },[nodeKey,selected,drive,placing]);
  const context = details && <div className="building-info">
    <strong>{details.roof ? 'Building highlighted' : 'Building outline unavailable'}</strong>

    {details.places.length > 0 && <>
      <h4>Nearby landmarks</h4>
      {details.places.map(({name,meters}) => <p key={name}>{name} · about {Math.max(5,Math.round(meters/5)*5)} m</p>)}
    </>}
  </div>;
  const mapped = rows.filter(hasPoint).length;
  const samePoint = selected && hasPoint(selected) ? directory.shelters.filter(s =>
    s.latitude === selected.latitude && s.longitude === selected.longitude && s.id !== selected.id
  ) : [];
  return <section className="shelter-atlas" data-collapsed={hiddenPanel} aria-label="Delhi city map">
    <div className="atlas-tools">
      <div className="pickup-tabs">
        <button aria-pressed={drive} onClick={() => switchView(true)}>{custom?'My drive':'Demo drive'}</button>
        <button aria-pressed={!drive} onClick={() => switchView(false)}>Shelter directory</button>
      </div>
      <div className="atlas-buttons">
        <button className="button secondary small" disabled={!connected} onClick={() => switchView(true,'point')}>+ Pickup point</button>
        <button className="button primary small" disabled={!connected} onClick={() => switchView(true,'request')}>+ Shelter</button>
      </div>
    </div>
    <div className="atlas-layout">
      <aside className="atlas-index" ref={indexRef}>
        {drive ? <>
          {!nodeKey && !hasPoint(draft) && <AddressSearch key={'search/'+placing} shelters={directory?.shelters}
            onChoose={pin=>switchView(true,placing || 'request',pin)} />}
          {!nodeKey && !placing && <>
            <div className="atlas-count">{points.length} pickup points · {requests.length} shelters</div>
            {archived.length>0 && <details key={removed || 'history'} className="map-removed" open={!!removed}>
              <summary>Removed shelters ({archived.length})</summary>
              {archived.map(row=><div key={row.id}>
                <span>{row.name} · {row.previousQuantity ?? row.quantity} blankets</span>
                <button type="button" disabled={saving || !connected} className="text-button"
                  onClick={()=>changeShelter(row,false)}>{removed===row.id?'Undo':'Restore'}</button>
              </div>)}
            </details>}
          </>}
          <DriveIndex key={nodeKey || placing} saving={saving} onRemove={row=>changeShelter(row,true)}
            onKind={setPlacing} onNavigate={onNavigate} context={context} {...{network, connected, onAdd, placing, draft}} selected={nodeKey} onSelect={setNodeKey} onCancel={() => switchView(true)} />
        </> : !directory ? <p className="empty-state">{failed ? 'Directory unavailable. Reload to retry.' : 'Loading directory…'}</p> : <>
        <header>
          <p className="eyebrow">Delhi · Public directory</p>
          <h2>{directory.shelters.length} shelter records</h2>
          <input type="search" placeholder="Search area, shelter or ID" aria-label="Search Delhi shelters"
            value={query} onChange={event => { setSelected(null); setQuery(event.target.value); }} />
          <select aria-label="Filter by district" value={district} onChange={event => { setDistrict(event.target.value); setSelected(null); }}>
            <option value="">All districts</option>
            {[...new Set(directory.shelters.map(s => s.district).filter(Boolean))].sort().map(d => <option key={d}>{d}</option>)}
          </select>
        </header>
        {selected ? <div className="atlas-detail" key={selected.id}>
          <button type="button" className="text-button" onClick={() => setSelected(null)}>← Back to {rows.length} results</button>
          <h3>{selected.name}</h3>
          <p>Some shelters are seasonal. Call to check today’s need.</p>
          {selected.name !== selected.address && <p>{selected.address}</p>}
          {selected.landmark && <p><a href={directory.landmarkSourceUrl} target="_blank" rel="noreferrer">Earlier DUSIB landmark listing ↗</a> · Confirm it is still current.</p>}
          <p>ID {selected.id}{selected.category && ' · ' + selected.category}</p>
          {selected.capacity != null && <p>Capacity: {selected.capacity} listed{selected.revisedCapacity != null && ` · ${selected.revisedCapacity} revised`}</p>}
          {hasPoint(selected) ? <>
            <p className="atlas-coords">{selected.latitude.toFixed(5)}° N · {selected.longitude.toFixed(5)}° E</p>
            {context}
            <div className="atlas-actions">
              {onSelectShelter && <button type="button" className="button primary" disabled={!connected} onClick={() => onSelectShelter(selected)}>Use as delivery</button>}
              <button type="button" className="button secondary" disabled={!connected} onClick={() => onAdd('point',selected)}>Use as pickup</button>
              <button type="button" className="text-button" disabled={!connected} onClick={() => switchView(true,'request',selected)}>Adjust delivery entrance</button>
              <a href={`https://www.google.com/maps/dir/?api=1&destination=${selected.latitude},${selected.longitude}`} target="_blank" rel="noreferrer">Directions ↗</a>
              <ShareLocation shelter={selected} />
            </div>
          </> : <>
            <p>No published coordinates. Check the location with the shelter.</p>
            <button type="button" className="text-button" disabled={!connected} onClick={() => switchView(true,'request',selected)}>Place delivery pin manually</button>
          </>}
          {samePoint.length > 0 && <><h4>Also at this location</h4>{samePoint.map(s =>
            <button key={s.id} type="button" className="atlas-row" onClick={() => setSelected(s)}>{s.name} · {s.id}</button>)}</>}
        </div> : <>
          <div className="atlas-count" role="status">{mapped} mapped · {rows.filter(s=>s.landmark).length} landmark hints{rows.length > mapped && ` · ${rows.length - mapped} without coordinates`}</div>
          <div className="atlas-results" key={term + district}>
            {!rows.length && <p>No matches. Try a different area.</p>}
            {rows.map(s => <button key={s.id} className="atlas-row" type="button" onClick={() => setSelected(s)}>
              <strong>{s.name}</strong>
              <span>ID {s.id}{s.category && ' · ' + s.category}{s.landmark && ' · ' + s.landmark}{!hasPoint(s) && ' · No coordinates'}</span>
            </button>)}
          </div>
        </>}
      </>}
      </aside>
      <CityView onDrop={connected ? pin=>switchView(true,'request',pin) : null} hiddenPanel={hiddenPanel} onToggle={() => setHiddenPanel(v=>!v)} setDetails={setDetails} {...{network,drive,nodeKey,placing,draft,setDraft}} onNode={setNodeKey} rows={drive ? EMPTY : rows} fullCity={drive || (!term && !district)} selected={selected} onPick={setSelected} onReset={() => switchView(drive)} />
    </div>
    <footer>
      {drive ? <span className="map-caption"><em className="point">P</em> Pickup <em className="request">D</em> Delivery <strong>┄┄</strong> Approved loads · Straight-line connections</span> : directory && <>
      <span><i /> Shelter <b>5</b> Grouped records</span>
      <span><a href={directory.sourceUrl} target="_blank" rel="noreferrer">{directory.source} ↗</a> · <a href={directory.mapUrl} target="_blank" rel="noreferrer">Coordinates ↗</a> · {String(directory.retrievedAt).slice(0,10)} · Confirm availability before dispatch.</span></>}
      <span>Delhi boundary (2011) · <a href="https://projects.datameet.org/maps/states/">DataMeet</a> via <a href="https://www.geoboundaries.org/">geoBoundaries</a> · <a href="https://creativecommons.org/licenses/by/2.5/in/">CC BY 2.5 IN</a></span>
    </footer>
  </section>;
}
