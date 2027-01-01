/** The file-type filters on the search page, and the file endings each one sends to /api/search as `typ`. */
export interface TypeFilter {
  key: string;
  label: string;
  ext: string[];
}

export const TYPE_FILTERS: TypeFilter[] = [
  { key: 'pdf', label: 'PDF', ext: ['pdf'] },
  { key: 'word', label: 'Word', ext: ['doc', 'docx', 'docm', 'rtf', 'odt'] },
  { key: 'excel', label: 'Excel', ext: ['xls', 'xlsx', 'xlsm', 'csv', 'ods'] },
  { key: 'powerpoint', label: 'PowerPoint', ext: ['ppt', 'pptx', 'odp'] },
  { key: 'ifc', label: 'IFC-Modell', ext: ['ifc', 'ifczip'] },
  { key: 'bild', label: 'Bilder', ext: ['jpg', 'jpeg', 'png', 'tif', 'tiff', 'heic'] },
  { key: 'text', label: 'Text', ext: ['txt', 'md'] },
  { key: 'plan', label: 'DWG, DXF', ext: ['dwg', 'dxf'] },
  { key: 'mail', label: 'E-Mail', ext: ['msg', 'eml'] },
  { key: 'video', label: 'Video', ext: ['mp4', 'm4v', 'mov', 'mkv', 'avi'] },
];

/** An ending without an entry above is a type of its own: "skp" -> key ".skp", label "SKP". */
const ownType = (ext: string): TypeFilter => ({ key: `.${ext}`, label: ext.toUpperCase(), ext: [ext] });

/** The type of a filter key; null for an unknown one. */
export const typeOf = (key: string): TypeFilter | null =>
  TYPE_FILTERS.find((f) => f.key === key) ?? (/^\.[a-z0-9_-]{1,12}$/.test(key) ? ownType(key.slice(1)) : null);

/** The types of these file endings: the known ones first, then the others by name. */
export function typesIn(endings: string[]): TypeFilter[] {
  const known = TYPE_FILTERS.filter((f) => f.ext.some((e) => endings.includes(e)));
  const others = endings.filter((e) => !TYPE_FILTERS.some((f) => f.ext.includes(e)) && typeOf(`.${e}`));
  return [...known, ...others.sort().map(ownType)];
}

/** "pdf,word" (from the address) -> the known filter keys, in TYPE_FILTERS order, then endings of their own. */
export function parseTypes(value: string | null): string[] {
  const keys = [...new Set((value ?? '').split(','))].filter((k) => typeOf(k));
  return [...TYPE_FILTERS.map((f) => f.key).filter((k) => keys.includes(k)), ...keys.filter((k) => k.startsWith('.'))];
}

/** Filter keys -> file endings for the API. */
export function extensionsFor(keys: string[]): string[] {
  return keys.flatMap((k) => typeOf(k)?.ext ?? []);
}

/** Show norms from the register with the files (default), hide them, or show only norms. */
export type NormMode = 'aus' | 'nur' | null;

export const NORM_MODES: { key: NormMode; label: string }[] = [
  { key: null, label: 'Mit Normen' },
  { key: 'aus', label: 'Ohne Normen' },
  { key: 'nur', label: 'Nur Normen' },
];

/**
 * "Art" (spec board "Karten"): what kind of result to show. File kinds narrow the files by ending; Normen and Projekte
 * switch the register rows and the project cards on or off. Nothing in the address (or all ticked) shows everything.
 */
export interface ArtKind {
  key: string;
  label: string;
  hint?: string;
  /** File endings of this kind; none for Normen and Projekte. */
  ext?: string[];
}

const IMAGE_EXT = ['jpg', 'jpeg', 'png', 'tif', 'tiff', 'heic'];
const PLAN_EXT = ['dwg', 'dxf'];

export const ART_KINDS: ArtKind[] = [
  {
    key: 'dateien', label: 'Dateien', hint: 'PDF, Word, Excel, Scans',
    ext: ['pdf', 'doc', 'docx', 'docm', 'rtf', 'odt', 'xls', 'xlsx', 'xlsm', 'csv', 'tsv', 'ods', 'ppt', 'pptx', 'odp', 'txt',
      'md', 'log', 'json', 'xml', 'html', 'htm', 'msg', 'eml', 'pln', 'pla', 'skp', '3dm', 'rvt', 'zip', 'mp4', 'm4v', 'mov',
      'mkv', 'avi', ''],
  },
  { key: 'normen', label: 'Normen', hint: 'nur Register' },
  { key: '3d', label: '3D-Modelle', hint: 'IFC', ext: ['ifc', 'ifczip'] },
  { key: 'bilder', label: 'Bilder', hint: 'mit Ort und Datum', ext: IMAGE_EXT },
  { key: 'projekte', label: 'Projekte' },
  { key: 'plaene', label: 'Pläne', hint: 'DWG, DXF', ext: PLAN_EXT },
];

const FILE_KINDS = ART_KINDS.filter((k) => k.ext);

/** Which Art kind a file ending belongs to. */
export function artOf(ext: string): string {
  const e = ext.toLowerCase();
  return FILE_KINDS.find((k) => k.key !== 'dateien' && k.ext!.includes(e))?.key ?? 'dateien';
}

/** Whether a Dateityp can have files under the chosen Art (tab): no PDF among the 3D models. */
export const typeFitsArt = (t: TypeFilter, art: string[] | null) =>
  art === null || !FILE_KINDS.some((k) => art.includes(k.key)) || t.ext.some((e) => art.includes(artOf(e)));

/** The norm rows for the chosen Art: hidden ("aus"), alone ("nur") or with the files (null). */
export function artNorms(f: Filters): NormMode {
  // A file type asks for files: norm rows are register entries, not files of that type (Mike: they still showed).
  // So does a tag.
  if (f.typ.length > 0 || f.tag.length > 0) return 'aus';
  if (f.art === null) return f.normen;
  if (!f.art.includes('normen')) return 'aus';
  return FILE_KINDS.some((k) => f.art!.includes(k.key)) ? null : 'nur';
}

/** File endings for the API from Dateityp and Art together; [] means no limit. */
export function fileExtensions(f: Filters): string[] {
  const typed = extensionsFor(f.typ);
  const kinds = f.art === null ? FILE_KINDS : FILE_KINDS.filter((k) => f.art!.includes(k.key));
  if (kinds.length === FILE_KINDS.length) return typed;
  const art = kinds.flatMap((k) => k.ext!);
  if (!typed.length) return art.length ? art : ['-'];
  const both = typed.filter((e) => f.art!.includes(artOf(e)));
  return both.length ? both : ['-']; // nothing fits both: ask for an ending no file has
}

/** A public data part with its own search, as an Art value (e.g. "ch.ausschreibungen", board "Idee 17"). */
export const isDataKind = (key: string) => /^[a-z]{2}\.[a-z0-9_-]{1,60}$/.test(key);
/** Data parts asked for by Art: [] = all that are on (no Art filter). */
export const dataKinds = (f: Filters) => (f.art === null ? [] : f.art.filter(isDataKind));
/** Whether to show result groups from public data at all. */
export const wantsData = (f: Filters) => f.art === null || f.art.some(isDataKind);

/** Show project cards among the results. */
export const artProjects = (f: Filters) => f.typ.length === 0 && f.tag.length === 0 && (f.art === null || f.art.includes('projekte'));

/** Every filter on the search page, as read from the address. */
export interface Filters {
  /** Project ids. */
  projekt: string[];
  /** TYPE_FILTERS keys, or ".skp" for an ending without one (typeOf). */
  typ: string[];
  /** Source ids. */
  quelle: string[];
  /** Tag ids (docs/tags.md). */
  tag: string[];
  /** "2023" or "2022-2023". */
  jahr: string | null;
  normen: NormMode;
  /** Art kinds ticked (ART_KINDS keys and public data part keys); null: all. */
  art: string[] | null;
  /** "Nur in" a folder (Idee 7): its path below the source root, with one source in `quelle`. */
  ordner: string | null;
  /** With the folder's subfolders (default); `unterordner=nein` in the address turns them off. */
  unterordner: boolean;
}

/** The address (?projekt=<id>,<id>&typ=pdf,word&quelle=<id>,<id>&jahr=2023&normen=aus) -> filters. Unknown values are dropped. */
export function readFilters(params: URLSearchParams): Filters {
  const jahr = params.get('jahr');
  const normen = params.get('normen');
  return {
    projekt: (params.get('projekt') ?? '').split(',').filter(Boolean),
    typ: parseTypes(params.get('typ')),
    quelle: (params.get('quelle') ?? '').split(',').filter(Boolean),
    tag: (params.get('tag') ?? '').split(',').filter(Boolean),
    jahr: jahr && /^\d{4}(-\d{4})?$/.test(jahr) ? jahr : null,
    normen: normen === 'aus' || normen === 'nur' ? normen : null,
    art: params.has('art')
      ? (params.get('art') ?? '').split(',').filter((k) => ART_KINDS.some((a) => a.key === k) || isDataKind(k))
      : null,
    ordner: params.get('ordner') || null,
    unterordner: params.get('unterordner') !== 'nein',
  };
}

/** Filter changes -> address values (null removes one). */
export function filterParams(changes: Partial<Filters>): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const [k, v] of Object.entries(changes)) {
    if (typeof v === 'boolean') out[k] = v ? null : 'nein'; // unterordner: on is the default
    else out[k] = Array.isArray(v) ? v.join(',') || null : (v ?? null);
  }
  return out;
}
