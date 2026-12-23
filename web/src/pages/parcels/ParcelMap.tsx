/**
 * The map view on Grundstücke: one marker per parcel, on a background the person picks (Mike 2026-12-21):
 *
 * - geo.admin.ch (default): swisstopo's grey national map plus, from zoom 15, the parcel boundaries of the cantonal
 *   cadastral survey (WMTS, free with "© swisstopo", fair use).
 * - OpenStreetMap: the standard OSM tiles ("© OpenStreetMap-Mitwirkende", tile usage policy: only what is on screen,
 *   no prefetching; best effort, so geo.admin.ch stays the default).
 *
 * From zoom 17 the map also loads every parcel in view (outline, address, area, year; read live by the server, not
 * stored). A click on one adds it to the register and selects it.
 *
 * Only tile requests and the visible area leave the office. Loaded lazily (Leaflet).
 */
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useEffect, useRef, useState } from 'react';
import { addClickedParcel, parcelsOnMap, swiss, type MapParcel, type ParcelRow } from './api';

export type Basemap = 'geoadmin' | 'osm';

const GEOADMIN = 'https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-grau/default/current/3857/{z}/{x}/{y}.jpeg';
const CADASTRE = 'https://wmts.geo.admin.ch/1.0.0/ch.kantone.cadastralwebmap-farbe/default/current/3857/{z}/{x}/{y}.png';
const OSM = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';

/** Closer than this, all parcels in view are loaded. */
const PARCEL_ZOOM = 17;
const PLANBLAU = '#1f3a5f';
const WALDGRUEN = '#2d5a3d';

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

/** "Schwyz 940 · Herrengasse 20 · 628 m² · 1981 · 5 Whg. · Projekt 2205" */
export function parcelTooltip(x: MapParcel): string {
  return [
    x.label, x.address, x.area_m2 && `${swiss(x.area_m2)} m²`, x.zone, x.year && `Baujahr ${x.year}`,
    x.dwellings && `${x.dwellings} Whg.`, x.project && `Projekt ${x.project.number}`,
  ].filter(Boolean).join(' · ');
}

export default function ParcelMap({ items, centre, selected, onSelect, onAdded, fitKey, basemap, onBasemap }: {
  items: ParcelRow[];
  /** Where the map opens when it is not the items themselves: the parcels of a place, most of them not stored. */
  centre?: { lat: number | null; lon: number | null }[];
  selected: string | null;
  onSelect: (id: string) => void;
  /** A parcel clicked on the map was stored: the page searches again so the list shows it. */
  onAdded?: (id: string) => void;
  /** The search the items belong to: the map zooms to the items once per search, not when the same search is
   * loaded again after a parcel was added. */
  fitKey?: string;
  basemap: Basemap;
  onBasemap: (b: Basemap) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const markers = useRef<L.LayerGroup | null>(null);
  const background = useRef<L.Layer[]>([]);
  const outlines = useRef<L.LayerGroup | null>(null);
  const [inView, setInView] = useState<MapParcel[]>([]);
  const [note, setNote] = useState<'far' | 'loading' | 'truncated' | 'error' | null>('far');
  const [error, setError] = useState('');
  const select = useRef(onSelect);
  select.current = onSelect;
  const addedRef = useRef(onAdded);
  addedRef.current = onAdded;

  useEffect(() => {
    if (!box.current || map.current) return;
    map.current = L.map(box.current, { scrollWheelZoom: true }).setView([46.99, 8.6], 11);
    outlines.current = L.layerGroup().addTo(map.current);
    markers.current = L.layerGroup().addTo(map.current);

    // All parcels in view, a moment after the map stops moving. A newer view cancels the older request.
    const m = map.current;
    let timer = 0;
    let request: AbortController | null = null;
    const load = () => {
      window.clearTimeout(timer);
      request?.abort();
      if (m.getZoom() < PARCEL_ZOOM) {
        setInView([]);
        setNote('far');
        return;
      }
      timer = window.setTimeout(() => {
        const ctl = new AbortController();
        request = ctl;
        setNote('loading');
        parcelsOnMap(m.getBounds().toBBoxString(), ctl.signal).then(
          (r) => {
            setInView(r.items);
            setNote(r.truncated ? 'truncated' : null);
          },
          (e: Error) => {
            if (e.name === 'AbortError') return;
            setError(e.message);
            setNote('error');
          },
        );
      }, 400);
    };
    m.on('moveend', load);
    load();
    return () => {
      window.clearTimeout(timer);
      request?.abort();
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

  useEffect(() => {
    if (!outlines.current) return;
    outlines.current.clearLayers();
    for (const x of inView) {
      const on = x.id !== null && x.id === selected;
      const colour = on || x.project ? WALDGRUEN : PLANBLAU;
      const shape = L.polygon(x.outline, { color: colour, weight: on ? 3 : 1, fillColor: colour, fillOpacity: on ? 0.2 : 0.05 });
      const tip = document.createElement('span'); // text only: names from outside never become HTML
      tip.textContent = parcelTooltip(x);
      shape.bindTooltip(tip, { sticky: true });
      shape.on('click', async (e: L.LeafletMouseEvent) => {
        if (x.id) return select.current(x.id);
        setNote('loading');
        try {
          const added = await addClickedParcel(x.egrid, e.latlng.lat, e.latlng.lng);
          setInView((all) => all.map((y) => (y.egrid === x.egrid ? { ...y, id: added.id, zone: added.zone } : y)));
          setNote(null);
          if (addedRef.current) addedRef.current(added.id);
          else select.current(added.id);
        } catch (err) {
          setError((err as Error).message);
          setNote('error');
        }
      });
      shape.addTo(outlines.current);
    }
  }, [inView, selected]);

  /** Close enough to load all parcels, at the selected parcel or where the map is. */
  function zoomIn() {
    const at = items.find((x) => x.id === selected);
    map.current?.setView(at?.lat && at.lon ? [at.lat, at.lon] : map.current.getCenter(), PARCEL_ZOOM);
  }

  // Zoom to the parcels when a new search brings its list, not when one is selected or added.
  const fitted = useRef<string | undefined>(undefined);
  useEffect(() => {
    const points = (centre ?? items).filter((x) => x.lat !== null && x.lon !== null).map((x) => [x.lat!, x.lon!] as L.LatLngTuple);
    if (!map.current || !points.length) return;
    if (fitKey !== undefined && fitted.current === fitKey) return;
    fitted.current = fitKey;
    map.current.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 17 });
  }, [items]); // eslint-disable-line react-hooks/exhaustive-deps -- `centre` and `fitKey` change together with `items`

  return (
    <div className="parcel-map-wrap">
      <div ref={box} className="parcel-map" role="region" aria-label="Karte der Grundstücke" />
      {note === 'far' && (
        <button type="button" className="parcel-map-note" onClick={zoomIn}>Näher zoomen lädt alle Parzellen im Ausschnitt</button>
      )}
      {note && note !== 'far' && (
        <span className="parcel-map-note" role="status">
          {note === 'loading' ? 'Parzellen werden geladen …'
            : note === 'truncated' ? 'Nicht alle Parzellen geladen: noch näher zoomen' : error}
        </span>
      )}
      <span className="segmented parcel-basemap" role="group" aria-label="Hintergrundkarte">
        {BASEMAPS.map((b) => (
          <button key={b.key} type="button" className={b.key === basemap ? 'on' : ''} aria-pressed={b.key === basemap}
            onClick={() => onBasemap(b.key)}>{b.label}</button>
        ))}
      </span>
    </div>
  );
}
