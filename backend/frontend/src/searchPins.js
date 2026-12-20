import { hasPoint } from './driveMap.js';
import { parseMap, fallback } from './googleMaps.js';

const normalize = value => value.toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu,' ').trim();

export function mappedMatches(shelters, query) {
  const term = normalize(query);
  if (!term) return [];
  const words = term.split(' ');
  return shelters.filter(hasPoint).map(row => {
    const name = normalize(row.name || '');
    const text = normalize([name,row.address,row.landmark,row.district,row.id].join(' '));
    const rank = row.id === term ? 0 : name.startsWith(term) ? 1 : text.includes(term) ? 2 : 3;
    return {row, rank, text};
  }).filter(({text}) => words.every(word => text.includes(word)))
    .sort((a,b) => a.rank-b.rank).map(({row}) => row);
}

export async function readPin(query, resolve) {
  let pin = parseMap(query);
  if (pin.short) {
    let url;
    try { url = await resolve(pin.short); }
    catch { throw Error('Could not open the short link. '+fallback); }
    if (!url) throw Error(fallback);
    pin = parseMap(url);
    if (pin.short) throw Error(fallback);
  }
  return {...pin, address:pin.name || ''};
}
