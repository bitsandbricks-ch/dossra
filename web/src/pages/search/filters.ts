/** The file-type filters on the search page, and the file endings each one sends to /api/search as `typ`. */
export interface TypeFilter {
  key: string;
  label: string;
  ext: string[];
}

export const TYPE_FILTERS: TypeFilter[] = [
  { key: 'pdf', label: 'PDF', ext: ['pdf'] },
  { key: 'word', label: 'Word', ext: ['doc', 'docx', 'rtf', 'odt'] },
  { key: 'excel', label: 'Excel', ext: ['xls', 'xlsx', 'csv', 'ods'] },
  { key: 'powerpoint', label: 'PowerPoint', ext: ['ppt', 'pptx', 'odp'] },
  { key: 'ifc', label: 'IFC-Modell', ext: ['ifc'] },
  { key: 'bild', label: 'Bilder', ext: ['jpg', 'jpeg', 'png', 'tif', 'tiff', 'heic'] },
  { key: 'text', label: 'Text', ext: ['txt', 'md'] },
];

/** "pdf,word" (from the address) -> the known filter keys, in TYPE_FILTERS order. */
export function parseTypes(value: string | null): string[] {
  const keys = new Set((value ?? '').split(',').filter(Boolean));
  return TYPE_FILTERS.filter((f) => keys.has(f.key)).map((f) => f.key);
}

/** Filter keys -> file endings for the API. */
export function extensionsFor(keys: string[]): string[] {
  return TYPE_FILTERS.filter((f) => keys.includes(f.key)).flatMap((f) => f.ext);
}

/** Show norms from the register with the files (default), hide them, or show only norms. */
export type NormMode = 'aus' | 'nur' | null;

export const NORM_MODES: { key: NormMode; label: string }[] = [
  { key: null, label: 'Mit Normen' },
  { key: 'aus', label: 'Ohne Normen' },
  { key: 'nur', label: 'Nur Normen' },
];

/** Every filter on the search page, as read from the address. */
export interface Filters {
  projekt: string | null;
  /** TYPE_FILTERS keys. */
  typ: string[];
  /** Source ids. */
  quelle: string[];
  /** "2023" or "2022-2023". */
  jahr: string | null;
  normen: NormMode;
  /** "Art": `dateien` (files and norms) and/or keys of public data parts (board "Idee 17"). Empty = everything. */
  art: string[];
}

/** The "Art" value for the office's own files and norms. */
export const ART_FILES = 'dateien';

/** With an "Art" filter that leaves out files, the file and norm results are hidden. */
export const showsFiles = (art: string[]) => art.length === 0 || art.includes(ART_FILES);
/** Public data parts asked for by the "Art" filter (none = all that are on). */
export const dataKinds = (art: string[]) => art.filter((a) => a !== ART_FILES);

/** The address (?projekt=&typ=pdf,word&quelle=<id>,<id>&jahr=2023&normen=aus&art=dateien,ch.ausschreibungen) -> filters. Unknown values are dropped. */
export function readFilters(params: URLSearchParams): Filters {
  const jahr = params.get('jahr');
  const normen = params.get('normen');
  return {
    projekt: params.get('projekt') || null,
    typ: parseTypes(params.get('typ')),
    quelle: (params.get('quelle') ?? '').split(',').filter(Boolean),
    jahr: jahr && /^\d{4}(-\d{4})?$/.test(jahr) ? jahr : null,
    normen: normen === 'aus' || normen === 'nur' ? normen : null,
    art: (params.get('art') ?? '').split(',').filter((a) => /^[a-z0-9._-]{1,80}$/.test(a)),
  };
}

/** Filter changes -> address values (null removes one). */
export function filterParams(changes: Partial<Filters>): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const [k, v] of Object.entries(changes)) out[k] = Array.isArray(v) ? v.join(',') || null : (v ?? null);
  return out;
}
