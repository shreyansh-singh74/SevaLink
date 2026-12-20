import { useEffect, useRef } from 'react';
import 'maplibre-gl/dist/maplibre-gl.css';
import './RunRoute.css';

const pickup = [77.18602, 28.64868];
const shelter = [77.2181, 28.65771]; // Delhi shelter directory 007

export default function RunRoute({ stage = 0 }) {
  const host = useRef(null);
  const status = ['Ready for pickup', 'Claimed', 'In transit'][stage] ?? 'Delivered';

  useEffect(() => {
    const node = host.current;
    let map, resize, cancelled = false;
    const start = async () => {
      try {
        const { default: lib } = await import('maplibre-gl');
        if (cancelled) return;
        map = new lib.Map({
          container: node, style: 'https://tiles.openfreemap.org/styles/liberty',
          interactive: false, attributionControl: { compact: true },
          bounds: [pickup, shelter],
        });
        const fit = () => {
          const { clientWidth: w, clientHeight: h } = node;
          if (!w || !h) return;
          map.resize();
          map.fitBounds([pickup, shelter], {
            padding: { top: h * .29, bottom: h * .29, left: w * .16, right: w * .16 },
            duration: 0,
          });
          const point = map.project(pickup);
          node.parentElement.style.setProperty('--route-x', point.x + 'px');
          node.parentElement.style.setProperty('--route-y', h - point.y + 'px');
        };
        resize = new ResizeObserver(fit);
        resize.observe(node);
        fit();
      } catch {
        // The labelled route diagram works independently of the basemap.
        resize?.disconnect();
        map?.remove();
        map = null;
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      start();
    });
    observer.observe(node);
    return () => {
      cancelled = true;
      observer.disconnect();
      resize?.disconnect();
      map?.remove();
    };
  }, []);

  return (
    <div className="run-route">
      <div className="run-route__map" ref={host} />
      <div className="run-route__path" role="img"
        aria-label={`Example trip from Karol Bagh to Lahori Gate shelter, Delhi. ${status}.`}>
        <svg width="100%" height="100%" aria-hidden="true">
          <line x1="0" y1="100%" x2="100%" y2="0" stroke="white" strokeWidth="6" />
          <line x1="0" y1="100%" x2="100%" y2="0" stroke="#103c2d" strokeWidth="3"
            strokeDasharray={stage >= 3 ? 'none' : '7 5'} />
        </svg>
        <span className="run-route__from">Karol Bagh</span>
        <span className="run-route__to">Lahori Gate</span>
        <i style={{ '--position': stage >= 3 ? '100%' : stage === 2 ? '50%' : '0%' }} />
      </div>
    </div>
  );
}
