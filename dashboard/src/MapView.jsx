import { useEffect, useRef } from 'react';
import L from 'leaflet';

export default function MapView({ junctions, ambulances }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerRef = useRef(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [11.0176, 76.9558],
      zoom: 16,
      zoomControl: true,
    });
    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; OpenStreetMap &copy; CARTO',
      maxZoom: 20,
    }).addTo(map);

    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layerRef.current;
    if (!group) return;
    group.clearLayers();

    junctions.forEach((j) => {
      const preempted = j.phase_state.startsWith('PREEMPT');
      const color = preempted ? '#10b981' : '#38bdf8';

      L.circle([j.lat, j.lon], {
        radius: j.geofence_m,
        color,
        weight: 2,
        fillColor: color,
        fillOpacity: preempted ? 0.22 : 0.08,
        dashArray: preempted ? '' : '6 6',
      })
        .bindTooltip(`${j.junction_id} (${j.geofence_m} m geofence)`, { direction: 'top' })
        .addTo(group);

      const dot = L.divIcon({
        className: 'll-junc-icon',
        html: `<div style="width:18px;height:18px;border-radius:9999px;background:${color};border:3px solid #020617;box-shadow:0 0 12px ${color};"></div>`,
        iconSize: [18, 18],
        iconAnchor: [9, 9],
      });
      L.marker([j.lat, j.lon], { icon: dot })
        .bindPopup(
          `<strong>${j.junction_id}</strong><br/>${j.name}<br/>State: ${j.phase_state}<br/>Active Lane: ${j.active_lane}`
        )
        .addTo(group);
    });

    ambulances.forEach((a) => {
      if (!a.position) return;
      const { lat, lon, speed_kmh, heading, emergency } = a.position;
      const bg = a.revoked ? '#64748b' : !a.active_dispatch ? '#f59e0b' : emergency ? '#ef4444' : '#3b82f6';
      const icon = L.divIcon({
        className: 'll-amb-icon',
        html: `<div style="padding:2px 7px;border-radius:9999px;background:${bg};color:white;font-size:11px;font-weight:700;border:2px solid white;white-space:nowrap;box-shadow:0 2px 10px rgba(0,0,0,0.6);">🚑 ${a.amb_id}</div>`,
        iconSize: [74, 24],
        iconAnchor: [37, 12],
      });
      L.marker([lat, lon], { icon })
        .bindTooltip(`${a.callsign} • ${speed_kmh.toFixed(1)} km/h • ${heading.toFixed(0)}°`, {
          direction: 'top',
          offset: [0, -10],
        })
        .addTo(group);
    });
  }, [junctions, ambulances]);

  return <div ref={containerRef} className="h-[360px] w-full rounded-xl border border-slate-800" />;
}
