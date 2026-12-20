// Accept explicit pins only. An @lat,lng camera centre does not establish a place.
const num = '[+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)';
const pair = new RegExp('^\\s*('+num+')\\s*,\\s*('+num+')\\s*$');
export const fallback = 'No exact pin found. In Google Maps, press and hold the location or right-click it, then copy its latitude and longitude here.';

export function coordinates(text) {
  const match = pair.exec(text);
  if (!match) return null;
  const latitude = Number(match[1]), longitude = Number(match[2]);
  return Math.abs(latitude)<=90 && Math.abs(longitude)<=180 ? {latitude, longitude} : null;
}

export function parseMap(text) {
  const raw = text.trim();
  const point = coordinates(raw);
  if (point) return point;
  if (raw.length>2048 || !raw.startsWith('https://') || /[\s\\\x00-\x1f\x7f]/.test(raw)) throw Error(fallback);
  let url, path;
  try {
    url = new URL(raw);
    path = decodeURIComponent(url.pathname);
  } catch {throw Error(fallback);}
  if (url.username || url.password || url.port || url.hash || /[\\\x00-\x1f\x7f]/.test(path)) throw Error(fallback);
  const host = url.hostname;
  if ((host==='maps.app.goo.gl' && /^\/[a-zA-Z0-9_-]{3,128}\/?$/.test(path)) ||
      (host==='goo.gl' && /^\/maps\/[a-zA-Z0-9_-]{3,128}\/?$/.test(path))) return {short:url.href};
  if (!/^(?:(?:www|maps)\.)?google\.(?:com|co\.in)$/.test(host) ||
      !(host.startsWith('maps.') && path==='/' || /^\/maps(?:\/?|\/(?:place|search|@[^/]*|data=[^/]*)(?:\/.*)?)$/.test(path))) {
    throw Error('Use a Google Maps place or pin link, or paste latitude, longitude.');
  }
  const pins = [];
  for (const data of [path,...url.searchParams.getAll('data')]) {
    const pattern = new RegExp('!3d('+num+')!4d('+num+')(?=!|/|$)','g');
    for (const [,lat,lng] of data.matchAll(pattern)) {
      const pin = coordinates(lat+','+lng);
      if (!pin) throw Error(fallback);
      pins.push(pin);
    }
  }
  const label = path.match(/^\/maps\/(?:place|search)\/([^/]+)/)?.[1];
  for (const value of [label, ...url.searchParams.getAll('query'), ...url.searchParams.getAll('q')]) {
    const pin = coordinates(value);
    if (pin) pins.push(pin);
  }
  if (!pins.length || pins.some(p => p.latitude!==pins[0].latitude || p.longitude!==pins[0].longitude)) throw Error(fallback);
  const result = {...pins[0],googleUrl:url.href};
  if (result.googleUrl.length>2048) throw Error(fallback);
  if (label && !coordinates(label) && !/^[-+0-9.]+°/.test(label)) {
    result.name=label.replaceAll('+',' ').trim().slice(0,80);
  }
  return result;
}

export function pinURL(value) {
  if (value.googleUrl) {
    try {
      const point = parseMap(value.googleUrl);
      if (point.googleUrl && point.latitude===value.latitude && point.longitude===value.longitude) return point.googleUrl;
    } catch { /* Use the selected pin when the original listing cannot be verified. */ }
  }
  return 'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent(value.latitude+','+value.longitude);
}
