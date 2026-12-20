// OpenMapTiles can group unrelated buildings in one MultiPolygon.
// Highlight only the polygon containing the pin, excluding courtyard holes.
function inRing([x,y], ring) {
  let inside = false;
  for (let i=0, j=ring.length-1; i<ring.length; j=i++) {
    const [ax,ay] = ring[i], [bx,by] = ring[j];
    if ((ay>y) !== (by>y) && x < (bx-ax)*(y-ay)/(by-ay)+ax) inside = !inside;
  }
  return inside;
}

export function atPin(point, features) {
  for (const {geometry} of features) {
    const parts = geometry.type === 'MultiPolygon' ? geometry.coordinates :
      geometry.type === 'Polygon' ? [geometry.coordinates] : [];
    for (const [outer,...holes] of parts) {
      if (inRing(point,outer) && !holes.some(hole => inRing(point,hole))) {
        return {type:'Feature',properties:{},geometry:{type:'Polygon',coordinates:[outer,...holes]}};
      }
    }
  }
  return null;
}

export function nearby([lng,lat], features) {
  const unique = new Map();
  for (const {properties, geometry} of features) {
    const name = properties['name:en'] || properties.name;
    if (!name || geometry.type !== 'Point') continue;
    const [x,y] = geometry.coordinates;
    const meters = Math.round(111195 * Math.hypot((x-lng)*Math.cos(lat*Math.PI/180), y-lat));
    if (meters > 350 || unique.get(name)?.meters <= meters) continue;
    unique.set(name,{name,meters});
  }
  return [...unique.values()].sort((a,b)=>a.meters-b.meters).slice(0,3);
}
