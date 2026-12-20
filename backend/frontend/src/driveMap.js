export const hasPoint = s => Number.isFinite(s?.latitude) && Number.isFinite(s?.longitude)
  && Math.abs(s.latitude) <= 90 && Math.abs(s.longitude) <= 180;
export const coords = s => [s.longitude, s.latitude];

export function driveNetwork(points, requests, assignments) {
  const nodes = [
    ...points.map(p => ({...p, key:'point/'+p.id, kind:'point', jobs:[]})),
    ...requests.map(r => ({...r, key:'request/'+r.id, kind:'request', jobs:[]})),
  ];
  const index = new Map(nodes.map(node => [node.key, node]));
  const links = [];
  let missing = 0;
  for (const job of assignments) {
    if (job.status === 'CANCELLED') continue;
    const from = index.get('point/'+job.collectionPointId);
    const to = index.get('request/'+job.shelterRequestId);
    if (!from || !to) { missing++; continue; }
    const link = { job, from:from.key, to:to.key };
    from.jobs.push(link);
    to.jobs.push(link);
    if (!hasPoint(from) || !hasPoint(to)) { missing++; continue; }
    links.push({type:'Feature', properties:{from:from.key, to:to.key},
      geometry:{type:'LineString', coordinates:[coords(from),coords(to)]}});
  }
  return { nodes, index, missing, routes:{type:'FeatureCollection', features:links} };
}

// Frame the selected point together with every connected endpoint.
export function linkedBounds(network, key) {
  const node = network.index.get(key);
  if (!hasPoint(node)) return null;
  const places = [node, ...node.jobs.map(link =>
    network.index.get(link.from === key ? link.to : link.from))].filter(hasPoint);
  const x = places.map(p => p.longitude);
  const y = places.map(p => p.latitude);
  return [[Math.min(...x),Math.min(...y)],[Math.max(...x),Math.max(...y)]];
}
