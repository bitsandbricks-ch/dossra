/**
 * The map view on Grundstücke: one marker per parcel, on a background the person picks (Mike 2026-12-21):
 *
 * - geo.admin.ch (default): swisstopo's grey national map plus, from zoom 15, the parcel boundaries of the cantonal
 *   cadastral survey (WMTS, free with "© swisstopo", fair use).
 * - OpenStreetMap: the standard OSM tiles ("© OpenStreetMap-Mitwirkende", tile usage policy: only what is on screen,
 *   no prefetching; best effort, so geo.admin.ch stays the default).
 *
 * Only tile requests for the visible area leave the office. Loaded lazily (Leaflet).
 */
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useEffect, useRef } from 'react';
import type { ParcelRow } from './api';

export type Basemap = 'geoadmin' | 'osm';

const GEOADMIN = 'https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-grau/default/current/3857/{z}/{x}/{y}.jpeg';
const CADASTRE = 'https://wmts.geo.admin.ch/1.0.0/ch.kantone.cadastralwebmap-farbe/default/current/3857/{z}/{x}/{y}.png';
const OSM = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';

export const BASEMAPS: { key: Basemap; label: string }[] = [
  { key: 'geoadmin', label: 'geo.admin.ch' },
  { key: 'osm', label: 'OpenStreetMap' },
];

function backgroundLayers(basemap: Basemap): L.Layer[] {
  if (basemap === 'osm') {
    return [L.tileLayer(OSM, {
      maxZoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-Mitwirkende</a>',
    })];
  }
  return [
    L.tileLayer(GEOADMIN, { maxZoom: 19, attribution: '© <a href="https://www.swisstopo.admin.ch">swisstopo</a>' }),
    // Parcel boundaries are only drawn close up; further out the tiles would be empty.
    L.tileLayer(CADASTRE, { minZoom: 15, maxZoom: 19, attribution: 'Amtliche Vermessung © Kantone' }),
  ];
}

export default function ParcelMap({ items, selected, onSelect, basemap, onBasemap }: {
  items: ParcelRow[];
  selected: string | null;
  onSelect: (id: string) => void;
  basemap: Basemap;
  onBasemap: (b: Basemap) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const markers = useRef<L.LayerGroup | null>(null);
  const background = useRef<L.Layer[]>([]);

  useEffect(() => {
    if (!box.current || map.current) return;
    map.current = L.map(box.current, { scrollWheelZoom: true }).setView([46.99, 8.6], 11);
    markers.current = L.layerGroup().addTo(map.current);
    return () => {
      map.current?.remove();
      map.current = null;
    };
  }, []);

  // Tiles sit in the tile pane, markers in the overlay pane above it, so swapping the background keeps the markers.
  useEffect(() => {
    if (!map.current) return;
    background.current.forEach((l) => l.remove());
    background.current = backgroundLayers(basemap);
    background.current.forEach((l) => l.addTo(map.current!));
  }, [basemap]);

  useEffect(() => {
    if (!map.current || !markers.current) return;
    markers.current.clearLayers();
    for (const x of items) {
      if (x.lat === null || x.lon === null) continue;
      const on = x.id === selected;
      const m = L.circleMarker([x.lat, x.lon], {
        radius: on ? 9 : 6, color: on ? '#2d5a3d' : '#1f3a5f', weight: 2, fillColor: on ? '#e7efe9' : '#fff', fillOpacity: 1,
      });
      m.bindTooltip(`${x.label}${x.address ? ` · ${x.address}` : ''}`);
      m.on('click', () => onSelect(x.id));
      m.addTo(markers.current);
    }
  }, [items, selected, onSelect]);

  // Zoom to the parcels when the list changes, not when one is selected.
  useEffect(() => {
    const points = items.filter((x) => x.lat !== null && x.lon !== null).map((x) => [x.lat!, x.lon!] as L.LatLngTuple);
    if (map.current && points.length) map.current.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 17 });
  }, [items]);

  return (
    <div className="parcel-map-wrap">
      <div ref={box} className="parcel-map" role="region" aria-label="Karte der Grundstücke" />
      <span className="segmented parcel-basemap" role="group" aria-label="Hintergrundkarte">
        {BASEMAPS.map((b) => (
          <button key={b.key} type="button" className={b.key === basemap ? 'on' : ''} aria-pressed={b.key === basemap}
            onClick={() => onBasemap(b.key)}>{b.label}</button>
        ))}
      </span>
    </div>
  );
}
