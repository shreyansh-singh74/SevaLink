import {pinURL} from './googleMaps';
import { useEffect, useState } from 'react';
import { coords, hasPoint } from './driveMap';

const labels = {ASSIGNED:'Assigned', OPEN:'Needs driver', CLAIMED:'Claimed', PICKED_UP:'In transit', DELIVERED:'Reported delivered'};
const kindLabel = node => node.kind === 'point' ? 'Pickup' : 'Delivery';
function amount(node) {
  if (node.kind === 'point') return (node.usableInventory ?? node.inventory) + ' available';
  const gap = Math.max(0, node.quantity - (node.allocatedQuantity || 0));
  return node.quantity + ' requested · ' + (gap ? gap + ' unallocated' : 'fully allocated');
}

export function DriveOverlay({ view, network, selected, onSelect, placing }) {
  useEffect(() => {
    if (!view) return;
    const {map, lib} = view;
    const source = map.getSource('connections');
    source.setData(network.routes);
    map.setPaintProperty('connections','line-opacity',selected ?
      ['case',['any',['==',['get','from'],selected],['==',['get','to'],selected]],0.98,0.15] : 0.8);
    const markers = network.nodes.filter(hasPoint).map(node => {
      const button = document.createElement('button');
      const pickup = node.kind === 'point';
      button.type = 'button';
      button.className = 'node-pin '+node.kind;
      button.disabled = !!placing;
      button.textContent = pickup ? 'P' : 'D';
      button.title = kindLabel(node)+' · '+node.name+' · '+amount(node);
      button.setAttribute('aria-label', button.title);
      button.setAttribute('aria-pressed', String(selected === node.key));
      button.onclick = event => {event.stopPropagation(); onSelect(node.key);};
      return new lib.Marker({element:button,anchor:pickup ? 'bottom' : 'top'})
        .setLngLat(coords(node)).addTo(map);
    });
    return () => {
      markers.forEach(marker => marker.remove());
      if (map.getStyle() && map.getSource('connections') === source) source.setData({type:'FeatureCollection',features:[]});
    };
  }, [view, network, selected, onSelect, placing]);
  return null;
}

export function DriveIndex({saving,onRemove,onKind,onNavigate,context,network, selected, onSelect, connected, onAdd, placing, draft, onCancel}) {
  const [confirming,setConfirming] = useState(false);
  const active = network.index.get(selected);
  const route = (name,hash,label) => onNavigate ? <button className="text-button" onClick={()=>onNavigate(name)}>{label}</button> : <a href={hash}>{label}</a>;
  if (placing) return <div className="atlas-detail map-placement">
    <div className="pickup-tabs">
      <button aria-pressed={placing==='request'} onClick={()=>onKind('request')}>Shelter</button>
      <button aria-pressed={placing==='point'} onClick={()=>onKind('point')}>Pickup point</button>
    </div>
    {draft?.name && <h3>{draft.name}</h3>}
    <p>{hasPoint(draft) ? 'Drag the pin to the entrance or tap to move it.' : 'Search above or tap the map to mark the entrance.'}</p>
    {hasPoint(draft) && <p className="atlas-coords" role="status">{draft.latitude.toFixed(6)}, {draft.longitude.toFixed(6)}</p>}
    <div className="atlas-actions">
      <button type="button" className="button primary" disabled={!connected} onClick={() => onAdd(placing,draft)}>
        {hasPoint(draft) ? (placing==='point'?'Add pickup details':'Add shelter details') : 'Enter location manually'}
      </button>
      <button type="button" className="text-button" onClick={onCancel}>Cancel</button>
    </div>
    {context}
  </div>;
  if (active) return <div className="atlas-detail" key={active.key}>
    <button type="button" className="text-button" onClick={() => onSelect(null)}>← All drive points</button>
    <h3>{kindLabel(active)} · {active.name}</h3>
    <p>{active.location}</p>
    {hasPoint(active) && <p className="atlas-coords">{active.latitude.toFixed(6)}, {active.longitude.toFixed(6)}</p>}
    <p>{active.priority && active.priority + ' · '}{amount(active)}</p>
    {hasPoint(active) && <div className="atlas-actions">
      <a href={pinURL(active)} target="_blank" rel="noreferrer">Open in Maps ↗</a>
      {route('places','#dispatch','Manage stock & requests')}
    </div>}
    {active.kind==='request' && <div className="map-remove">
      {active.allocatedQuantity>0 ? <p>Release assigned blankets before removing this shelter. Collected loads stay on record.</p>
        : confirming ? <>
          <p>Remove {active.name} and its request for {active.quantity} blankets from this drive?</p>
          <div className="atlas-actions">
            <button className="button secondary" disabled={saving || !connected} onClick={()=>onRemove(active)}>Confirm removal</button>
            <button className="text-button" disabled={saving} onClick={()=>setConfirming(false)}>Keep shelter</button>
          </div>
        </> : <button className="text-button" disabled={!connected} onClick={()=>setConfirming(true)}>Remove shelter</button>}
    </div>}
    {active.jobs.length>0 && <h4>Assigned loads · {active.jobs.length}</h4>}
    {!active.jobs.length && <div className="atlas-actions">{route('assign','#plan','Review allocation')}</div>}
    {active.jobs.map(({from,to,job}) => {
      const other = network.index.get(active.key === from ? to : from);
      return <button key={job.id} className="atlas-row" onClick={() => onSelect(other.key)}>
        <strong>{active.key === from ? 'To' : 'From'} {other.name} · {job.quantity}</strong>
        <span>{job.receiptAt ? job.receivedQuantity+' received · '+(job.quantity-job.receivedQuantity-(job.resolved||0))+' outstanding' : labels[job.status]} · #{job.id.slice(-6)}</span>
      </button>;
    })}
    {active.jobs.length>0 && <div className="atlas-actions">{route('trips','#pickups','Manage pickups')}</div>}
    {context}
  </div>;
  return <div className="atlas-results">
    {!connected && <p role="status">Drive data unavailable or connecting. The shelter directory is still available.</p>}
    {connected && <p className="map-hint">Tap the map to add a location.{network.nodes.length>0 && ' Select a pin to manage it.'}</p>}
    {network.nodes.map(node => <button key={node.key} className="atlas-row node-row" onClick={() => onSelect(node.key)}>
      <i className={node.kind} aria-hidden="true">{node.kind === 'point' ? 'P' : 'D'}</i>
      <div><strong>{node.name}</strong><span>{kindLabel(node)} · {amount(node)}{!hasPoint(node) && ' · No coordinates'}</span></div>
    </button>)}
    {network.missing > 0 && <p>{network.missing} loads missing a mapped endpoint.</p>}
  </div>;
}
