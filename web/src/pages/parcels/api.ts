/**
 * Calls for the Grundstücke pages (/api/grundstuecke*), and the filters as they live in the address:
 *
 *   /grundstuecke?q=Lindenstrasse&kanton=ZG,SZ&gemeinde=Oberägeri&zone=W2,W3&flaeche=800-2000&baujahr=1950-1980
 *                 &projekt=mit|ohne&sel=<parcel id>&ansicht=karte&karte=osm (map background; default geo.admin.ch)
 *   /grundstuecke/<parcel id>#gwr   everything about one parcel (ParcelPage.tsx)
 *
 * Public data only. The server never sends owner names: the Grundbuch card links to the canton's own lookup.
 */
import { ApiError, del, get, post, withParams } from '../../api';

export interface ParcelProject {
  id: string;
  number: string;
  name: string;
}

export interface ParcelRow {
  id: string;
  egrid: string;
  canton: string;
  municipality: string;
  number: string;
  /** "Oberägeri 1234" */
  label: string;
  address: string | null;
  zone: string | null;
  area_m2: number | null;
  /** Construction year of the oldest building. */
  year: number | null;
  /** LV95 easting and northing. */
  e?: number | null;
  n?: number | null;
  lat: number | null;
  lon: number | null;
  project: ParcelProject | null;
}

/** A parcel in the public registers that is not stored yet. */
export interface ParcelCandidate {
  egrid: string;
  canton: string;
  municipality: string;
  number: string;
}

/** The village or municipality that was searched: the list then has every parcel in a square around its centre. */
export interface ParcelPlace {
  name: string;
  canton: string;
  /** The municipality a village belongs to; null for a municipality. */
  of: string | null;
  size_m: number;
  /** The same name elsewhere, as searches: "Buchs SG". */
  others: string[];
  truncated: boolean;
}

export interface ParcelSearch {
  total: number;
  /** `id` is null for a parcel of a place that nobody opened yet; addClickedParcel stores it. */
  items: (Omit<ParcelRow, 'id'> & { id: string | null })[];
  place?: ParcelPlace;
  query: { kind: 'egrid' | 'egid' | 'coord' | 'text'; text: string };
  /**
   * Set when the server looked online. `candidates`: a parcel number that fits several municipalities; `more`: there
   * are more than geo.admin.ch lists at once.
   */
  online: { found: boolean; note: string | null; candidates?: ParcelCandidate[]; more?: boolean } | null;
}

export interface Building {
  egid: number;
  address: string | null;
  year: number | null;
  dwellings: number | null;
  category: string | null;
  heating: string | null;
}

export interface ParcelDetail extends ParcelRow {
  bfs_nr: number | null;
  zone_text: string | null;
  noise_level: string | null;
  oereb_note: string | null;
  source: string;
  fetched_at: string | null;
  buildings: Building[];
  projects: (ParcelProject & { status: string })[];
  grundbuch: {
    blatt: string;
    owner_lookup: { label: string; url: string; note: string | null } | null;
    extracts: { id: string; name: string; path: string; mtime: string | null }[];
  };
}

/** A parcel on the visible part of the map, read live and not stored. `id` is set when it is in the register. */
export interface MapParcel {
  id: string | null;
  egrid: string;
  number: string;
  canton: string;
  label: string;
  address: string | null;
  area_m2: number | null;
  year: number | null;
  buildings: number;
  dwellings: number | null;
  zone: string | null;
  project: ParcelProject | null;
  /** Outer rings as [lat, lon]. */
  outline: [number, number][][];
}

/** What one data part (ch.inventare, ...) says about a parcel. */
export interface ParcelPart {
  key: string;
  name: string;
  source: string;
  /** da: read (no items = nothing found) · aus: switched off · kanton_aus: not read for this canton · fehlt: no reader yet */
  status: 'da' | 'laeuft' | 'fehler' | 'aus' | 'kanton_aus' | 'fehlt';
  error: string | null;
  items: { title: string; summary: string | null; kind: string | null; url: string | null; published?: string | null }[];
  total: number;
  /** What the entries cover, e.g. "Gemeinde Schwyz". */
  scope: string | null;
  note: string | null;
  fetched_at: string | null;
}

export interface ParcelData {
  sections: { key: string; parts: ParcelPart[] }[];
  /** The server is asking the sources right now. */
  running: boolean;
}

export interface ParcelOptions {
  cantons: { value: string; count: number }[];
  municipalities: { value: string; canton: string; count: number }[];
  zones: { value: string; count: number }[];
}

export interface ParcelFilters {
  kanton: string[];
  gemeinde: string[];
  zone: string[];
  flaeche: string | null;
  baujahr: string | null;
  projekt: 'mit' | 'ohne' | null;
}

const list = (v: string | null) => (v ? v.split(',').map((x) => x.trim()).filter(Boolean) : []);

export function readParcelFilters(p: URLSearchParams): ParcelFilters {
  const projekt = p.get('projekt');
  return {
    kanton: list(p.get('kanton')),
    gemeinde: list(p.get('gemeinde')),
    zone: list(p.get('zone')),
    flaeche: p.get('flaeche'),
    baujahr: p.get('baujahr'),
    projekt: projekt === 'mit' || projekt === 'ohne' ? projekt : null,
  };
}

/** Filters as address values; empty ones become null (removed). */
export function parcelFilterParams(f: Partial<ParcelFilters>): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const [k, v] of Object.entries(f)) out[k] = Array.isArray(v) ? (v.length ? v.join(',') : null) : (v ?? null);
  return out;
}

function apiParams(q: string, f: ParcelFilters) {
  return { q, ...parcelFilterParams(f) };
}

export const searchParcels = (q: string, f: ParcelFilters, limit = 50, signal?: AbortSignal) =>
  get<ParcelSearch>('/api/grundstuecke', { ...apiParams(q, f), limit }, signal);
export const parcelOptions = () => get<ParcelOptions>('/api/grundstuecke/optionen');
export const parcelDetail = (id: string) => get<ParcelDetail>(`/api/grundstuecke/${id}`);
/** Every parcel in a map section; bbox is "west,south,east,north" (WGS84). */
export const parcelsOnMap = (bbox: string, signal?: AbortSignal) =>
  get<{ items: MapParcel[]; truncated: boolean }>('/api/grundstuecke/karte', { bbox }, signal);
/** The parcel clicked on the map: the server looks it up once and adds it to the register. */
export const addClickedParcel = (egrid: string, lat: number, lon: number) =>
  post<ParcelDetail>('/api/grundstuecke/holen', { egrid, lat, lon });
export const parcelData = (id: string) => get<ParcelData>(`/api/grundstuecke/${id}/daten`);
export const refreshParcelData = (id: string) => post<ParcelData>(`/api/grundstuecke/${id}/daten`);
export const refreshParcel = (id: string) => post<ParcelDetail>(`/api/grundstuecke/${id}/aktualisieren`);
export const exportUrl = (q: string, f: ParcelFilters) => withParams('/api/grundstuecke/export.xlsx', apiParams(q, f));

/** Exports from the canton, uploaded for one parcel. `refusal`: why nothing can be imported here. */
export interface ParcelImports {
  refusal: string | null;
  formats: string;
  terms: string | null;
  terms_url: string | null;
  items: {
    id: string;
    name: string;
    size: number;
    source: string;
    uploaded_by: string;
    created_at: string;
    can_delete: boolean;
    egrid_found: boolean;
    facts: { label: string; value: string }[];
    features: { layer: string; values: Record<string, string> }[];
  }[];
}

export const parcelImports = (id: string) => get<ParcelImports>(`/api/grundstuecke/${id}/importe`);
export const importUrl = (id: string, importId: string) => `/api/grundstuecke/${id}/importe/${importId}`;
export const deleteImport = (id: string, importId: string) => del<ParcelImports>(importUrl(id, importId));

export async function uploadImport(id: string, file: File): Promise<ParcelImports> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`/api/grundstuecke/${id}/importe`, { method: 'POST', credentials: 'same-origin', body: form });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, typeof data?.detail === 'string' ? data.detail : 'Der Import ging nicht.');
  return data;
}

/** 1240 -> "1'240" (Swiss thousands separator). */
export function swiss(n: number | null | undefined): string {
  if (n === null || n === undefined) return '–';
  return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, "'");
}

/** 190123456 -> "190 123 456", as printed on GWR extracts. */
export function egid(n: number): string {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
}

/** "800-2000" -> "800–2000 m²"; "1950-" -> "ab 1950". Plain numbers, as on the board. */
export function rangeLabel(v: string | null, unit = ''): string | null {
  if (!v) return null;
  const [lo, hi] = v.includes('-') ? v.split('-') : [v, v];
  const u = unit ? ` ${unit}` : '';
  if (lo && hi && lo === hi) return `${lo}${u}`;
  if (lo && hi) return `${lo}–${hi}${u}`;
  if (lo) return `ab ${lo}${u}`;
  if (hi) return `bis ${hi}${u}`;
  return null;
}
