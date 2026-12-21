/**
 * The map view on Grundstücke: one marker per parcel on swisstopo's grey national map (WMTS from geo.admin.ch, free
 * with "© swisstopo"). Only tile requests for the shown area leave the office. Loaded lazily (Leaflet).
 */
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useEffect, useRef } from 'react';
import type { ParcelRow } from './api';

const TILES = 'https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-grau/default/current/3857/{z}/{x}/{y}.jpeg';

export default function ParcelMap({ items, selected, onSelect }: {
  items: ParcelRow[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!box.current || map.current) return;
    map.current = L.map(box.current, { scrollWheelZoom: true }).setView([46.99, 8.6], 11);
    L.tileLayer(TILES, { maxZoom: 19, attribution: '© swisstopo' }).addTo(map.current);
    layer.current = L.layerGroup().addTo(map.current);
    return () => {
      map.current?.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    if (!map.current || !layer.current) return;
    layer.current.clearLayers();
    for (const x of items) {
      if (x.lat === null || x.lon === null) continue;
      const on = x.id === selected;
      const m = L.circleMarker([x.lat, x.lon], {
        radius: on ? 9 : 6, color: on ? '#2d5a3d' : '#1f3a5f', weight: 2, fillColor: on ? '#e7efe9' : '#fff', fillOpacity: 1,
      });
      m.bindTooltip(`${x.label}${x.address ? ` · ${x.address}` : ''}`);
      m.on('click', () => onSelect(x.id));
      m.addTo(layer.current);
    }
  }, [items, selected, onSelect]);

  // Zoom to the parcels when the list changes, not when one is selected.
  useEffect(() => {
    const points = items.filter((x) => x.lat !== null && x.lon !== null).map((x) => [x.lat!, x.lon!] as L.LatLngTuple);
    if (map.current && points.length) map.current.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 17 });
  }, [items]);

  return <div ref={box} className="parcel-map" role="region" aria-label="Karte der Grundstücke" />;
}
