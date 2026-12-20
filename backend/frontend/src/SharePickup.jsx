import { useState } from 'react';
import './share.css';

function mapLink(place) {
  const { latitude, longitude } = place || {};
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return null;
  return 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(latitude + ',' + longitude);
}

function ShareMessage({ url, description, details }) {
  const [result, setResult] = useState('');
  const message = [description, url, details].filter(Boolean).join('\n');
  const comment = [description, details].filter(Boolean).join('\n');
  const telegram = 'https://t.me/share/url?url=' + encodeURIComponent(url) + '&text=' + encodeURIComponent(comment);

  async function copy() {
    try {
      await navigator.clipboard.writeText(message);
      setResult('copied');
    } catch {
      setResult('manual');
    }
  }

  return <div className="share-message">
    <a href={telegram} target="_blank" rel="noopener noreferrer">Share on Telegram ↗</a>
    <button type="button" onClick={copy}>Copy message</button>
    <span role="status">{result === 'copied' ? 'Message copied.' : result === 'manual' && 'Select and copy the message below.'}</span>
    {result === 'manual' && <textarea readOnly rows={5} aria-label="Message to copy"
      onFocus={event => event.target.select()} value={message} />}
  </div>;
}

export function ShareLocation({ shelter }) {
  const url = mapLink(shelter);
  if (!url) return null;
  const description = [
    [shelter.name, shelter.address || shelter.district, shelter.id].filter(Boolean).join(' · '),
    'Confirm the location and operating status before visiting.',
  ].join('\n');
  return <ShareMessage key={description} url={url} description={description} />;
}

export default function SharePickup({ item, point, destination, offer }) {
  const pickup = mapLink(point);
  const drop = mapLink(destination);
  if (!pickup || !drop) return null;
  const description = [
    'SevaLink · SIMULATED pickup · Do not dispatch',
    item.quantity + ' blankets · ' + item.id,
    'Collect from ' + item.collectionPointName, point.location,
  ].join('\n');
  const details = [
    'Deliver to ' + item.shelterName, destination.location, drop,
    item.status === 'OPEN' && offer ? 'Claim all or part in Telegram after linking your volunteer account.\n' + offer :
    item.status === 'OPEN' ? 'Reply to the coordinator to confirm. This message does not reserve the pickup.' : 'Already claimed. Check with the coordinator before any change.',
  ].join('\n');
  return <div className="route-links">
    <a href={pickup} target="_blank" rel="noopener noreferrer">Pickup map ↗</a>
    <a href={drop} target="_blank" rel="noopener noreferrer">Shelter map ↗</a>
    <ShareMessage key={description + details} url={pickup} description={description} details={details} />
  </div>;
}
