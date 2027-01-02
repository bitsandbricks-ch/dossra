/**
 * The API client: one small fetch wrapper and the calls the shell and the search page use.
 *
 * Other pages (projects, norms, admin) keep their own calls next to the page, in a file like
 * `pages/projects/api.ts`, built on `get`, `post`, `put` and `del` from here. That way each page
 * owns its own code and this file stays short. The server's full contract is at /api/docs.
 */
import type { Features } from './features';
import type { Tag } from './pages/tags/api';

/** An answer the server refused. `status` is the HTTP status; `message` is the server's German text. */
export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

/** Called on every 401, so the app can show the sign-in page. Set once in AuthProvider. */
let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null): void {
  onUnauthorized = fn;
}

type Params = Record<string, string | number | boolean | string[] | null | undefined>;

/** `/api/search` + `{q: 'holz', typ: ['pdf', 'docx']}` -> `/api/search?q=holz&typ=pdf&typ=docx`. Empty values are left out. */
export function withParams(path: string, params?: Params): string {
  if (!params) return path;
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue;
    if (Array.isArray(value)) value.forEach((v) => qs.append(key, v));
    else qs.append(key, String(value));
  }
  const s = qs.toString();
  return s ? `${path}?${s}` : path;
}

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, {
    method,
    credentials: 'same-origin', // the session is an HttpOnly cookie
    headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    let message = res.status >= 500 ? 'Der Server antwortet nicht richtig. Versuch es gleich nochmals.' : 'Anfrage abgelehnt.';
    try {
      const data = await res.json();
      // FastAPI answers {detail: "text"} or, for invalid input, {detail: [{msg: ...}]}.
      if (typeof data?.detail === 'string') message = data.detail;
      else if (Array.isArray(data?.detail) && data.detail[0]?.msg) message = 'Eingabe ungültig: ' + data.detail[0].msg;
    } catch {
      // not JSON: keep the default text
    }
    if (res.status === 401 && onUnauthorized && !path.startsWith('/api/auth/')) onUnauthorized();
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const get = <T>(path: string, params?: Params, signal?: AbortSignal) => request<T>('GET', withParams(path, params), undefined, signal);
export const post = <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {});
export const put = <T>(path: string, body?: unknown) => request<T>('PUT', path, body ?? {});
export const patch = <T>(path: string, body?: unknown) => request<T>('PATCH', path, body ?? {});
export const del = <T>(path: string) => request<T>('DELETE', path);

// ── Sign-in (/api/auth/*) ───────────────────────────────────────────────────

export interface Me {
  id: string;
  email: string;
  name: string;
  role: string;
  nas_groups: string[];
  office: string;
  /** buero (default) or privat: Dossra at home (docs/privat.md). */
  mode?: 'buero' | 'privat';
  /** System › Funktionen: switches, areas and labels (src/features.ts). */
  features?: Features;
  /** AI answers are set up and on: the rail shows Chat. */
  ai?: boolean;
}

export const login = (email: string, password: string) => post<Me>('/api/auth/login', { email, password });
export const logout = () => post<{ ok: boolean }>('/api/auth/logout');
export const me = () => get<Me>('/api/auth/me');

// ── Search and documents (/api/search, /api/documents/*) ───────────────────

export interface ProjectRef {
  id: string;
  number: string;
  name: string;
  phase?: string | null;
}

export interface SearchHit {
  id: string;
  name: string;
  title: string | null;
  ext: string;
  path: string;
  folder: string;
  source: string | null;
  /** The source's id: with `path` it opens the file's folder in the folder browser (/dateien/ordner/<id>?pfad=). */
  source_id?: string;
  open_url: string | null;
  /** Text around the match; the matched words are wrapped in <b>…</b>, everything else is escaped. */
  snippet: string;
  /** Page label of the best match ("7", "Blatt 2"), or null for files without pages. */
  page: string | null;
  /** Other pages with matches. */
  pages: string[];
  modified: string;
  size: number;
  ocr: boolean;
  project: ProjectRef | null;
  /** Relevance from the index; comparable with NormCard.score in the same answer. */
  score?: number;
  /** False when the file was found only by name or folder: its text was not read (yet, error, too big, none). */
  text_searched?: boolean;
  /** Why the text was not searched ("Wird noch gelesen", the reading error, ...). */
  text_note?: string | null;
  /** Relevance meter: matching pages or entries in the file ("12 Stellen"). */
  places?: number;
  /** Relevance meter: search words found in the file, of `words` ("beide Begriffe", "1 von 2 Begriffen"). */
  words_found?: number;
  words?: number;
  /** Other matching files with the same content, oldest first; the hit itself is the oldest ("4 Kopien"). */
  copies?: { id: string; name: string; path: string; source: string | null }[];
}

export interface NormSection {
  ziffer: string;
  titel?: string;
  notiz?: string;
}

/** A row of the norm register. Register only: never holds or shows norm text (SIA licence). */
export interface NormCard {
  id: string;
  code: string;
  edition: string | null;
  title: string;
  publisher: string | null;
  status: 'gültig' | 'ersetzt' | 'zurückgezogen' | 'Entwurf' | string;
  viewer_url: string | null;
  office_note: string | null;
  /** Section numbers with the office's own words, never SIA text. */
  sections: NormSection[];
  verified: boolean;
  /** Relevance from the index; comparable with SearchHit.score in the same answer. */
  score?: number;
  /** Set when the hit is in the entry's full text ("Volltext im Index"): the page ("S. 7") and the marked words. */
  page?: string | null;
  snippet?: string | null;
}

export interface SearchResult {
  query: string;
  documents: number;
  pages: number;
  took_ms: number;
  /** The query could not be read (unbalanced quote, bracket); German text for the person. */
  error: string | null;
  hits: SearchHit[];
  norms: NormCard[];
  scope: { id: string; number: string; name: string } | null;
  offset: number;
  limit: number;
  /** Matching files per extension, over all matches: counts for the "Art" filter. */
  ext_counts?: Record<string, number>;
  /** The counts in the filter menus for this search (first page only). */
  choices?: FoundChoices | null;
  /** Visible projects with matching files, most matches first: the project cards among the results. */
  projects?: ProjectHitCard[];
  /** Matching files hidden by search exclusion rules (System › Ausschlüsse), and those rules' patterns. */
  hidden?: number;
  hidden_by?: string[];
  /** The search is a question; the results are for these words from it. */
  question?: boolean;
  question_words?: string[];
  /** The AI can be asked (System › KI-Antworten). */
  ai?: boolean;
}

/** The counts in the filter menus: values with matching files; `hits` = files, null when there are too many to count. */
export interface FoundChoices {
  /** By file ending. */
  ext: Record<string, number | null>;
  sources: { id: string; name: string; hits: number | null }[];
  projects: { id: string; number: string; name: string; status: string; hits: number | null }[];
}

export interface ProjectHitCard {
  id: string;
  number: string;
  name: string;
  phase: string | null;
  /** Matching files in this project. */
  hits: number;
}

export interface SearchParams {
  q: string;
  /** Project ids. */
  projekt?: string[];
  typ?: string[];
  /** Source ids (NAS shares and other connectors). */
  quelle?: string[];
  /** Tag ids: files with any of them or a tag below. */
  tag?: string[];
  /** File year: "2023" or "2020-2023". */
  jahr?: string | null;
  /** "neu": newest first instead of by relevance. */
  sort?: 'neu' | null;
  /** "Nur in" a folder (path below the source root, with one source in `quelle`); its subfolders too unless false. */
  ordner?: string | null;
  unterordner?: boolean;
  /** "aus": show the files that search exclusion rules would hide. */
  ausschluss?: 'aus' | null;
  /** True: every copy of a file is its own hit, instead of one hit with `copies`. */
  kopien?: boolean;
  offset?: number;
  limit?: number;
}

export const search = (p: SearchParams, signal?: AbortSignal) =>
  get<SearchResult>('/api/search', {
    q: p.q, projekt: p.projekt, typ: p.typ, quelle: p.quelle, tag: p.tag, jahr: p.jahr, sort: p.sort ?? undefined,
    ordner: p.ordner ?? undefined, unterordner: p.unterordner === false ? 'false' : undefined, offset: p.offset,
    limit: p.limit, ausschluss: p.ausschluss ?? undefined, kopien: p.kopien ? 'true' : undefined,
  }, signal);

/** Choices for the filter dropdowns: only what this person can see. */
export interface SearchOptions {
  /** `files` false: none in the index. */
  projects: { id: string; number: string; name: string; status: string; files?: boolean }[];
  sources: { id: string; name: string }[];
  /** File endings in the index whose content is read. */
  ext?: string[];
  /** Newest first. */
  years: number[];
  /** "Art" filter: public data parts with their own result group (board "Idee 17"). */
  kinds?: DataKind[];
  /** "Tag" filter: every tag, in the order of the tree. */
  tags?: Tag[];
}

export const searchOptions = () => get<SearchOptions>('/api/search/options');

// ── Public data in search (board "Idee 17") ─────────────────────────────────

export interface DataKind {
  key: string;
  name: string;
}

export interface DataItem {
  id: string;
  title: string;
  summary: string | null;
  kind: string | null;
  published: string | null;
  place: string | null;
  canton: string | null;
  url: string | null;
  /** Site hits: the project at whose address it was found. */
  project?: { id: string; number: string | null } | null;
}

/** One result group: stored entries (feed), hits at the office's project addresses (site), or a link to search
 * elsewhere (link). */
export interface DataGroup {
  key: string;
  name: string;
  module: string;
  source: string;
  access: { key: string; label: string; icon: string };
  mode: 'feed' | 'site' | 'link';
  /** Shown under the group when the source's terms ask for it. */
  note: string | null;
  total: number;
  items: DataItem[];
  link: { label: string; url: string; external: boolean } | null;
}

export const dataSearch = (q: string, art: string[], signal?: AbortSignal) =>
  get<{ groups: DataGroup[] }>('/api/daten/suche', { q, art: art.length ? art.join(',') : null }, signal);

export interface DocumentInfo {
  id: string;
  name: string;
  title: string | null;
  path: string;
  /** The source the file is in: with `path` it opens the file's folder (/dateien/ordner/<id>?pfad=). */
  source?: { id: string; name: string | null };
  ext: string;
  size: number;
  modified: string;
  status: string;
  note: string | null;
  ocr: boolean;
  open_url: string | null;
  pages: { no: number; label: string | null; chars: number }[];
}

export interface DocumentPageText {
  no: number;
  label: string | null;
  text: string;
}

export const documentInfo = (id: string) => get<DocumentInfo>(`/api/documents/${encodeURIComponent(id)}`);
export const documentPage = (id: string, no: number) =>
  get<DocumentPageText>(`/api/documents/${encodeURIComponent(id)}/pages/${no}`);
/** The file itself, read by the server through the NAS connection (for people without the NAS mounted). */
export const documentFileUrl = (id: string) => `/api/documents/${encodeURIComponent(id)}/file`;

// ── Start page and status bar (/api/overview) ──────────────────────────────

export interface Overview {
  office: string;
  files: number;
  indexed: number;
  pending: number;
  errors: number;
  last_sync: string | null;
  sources: number;
  /** Switched-on sources whose last sync or check failed (header "NAS verbunden"). */
  source_problems: number;
  alerts: { id: string; title: string; kind: string; created: string }[];
  projects: ProjectRef[];
}

export const overview = () => get<Overview>('/api/overview');

// ── Start page (/api/start, board "Start") ─────────────────────────────────

export interface StartData {
  /** First name of the signed-in person ("Lea"). */
  name: string;
  /** Files this person may search, and projects they may see. */
  files: number;
  projects_total: number;
  opened: { id: string; name: string; title: string | null; ext: string; folder: string; project: { id: string; number: string } | null; opened: string }[];
  saved: {
    id: string; name: string; query: string; types: string[]; scope: 'privat' | 'gruppe' | 'projekt' | 'buero'; group_name: string | null;
    project: { id: string; number: string; name: string } | null; mine: boolean;
    /** Files new or changed since the person last opened the search; null before the first time. */
    new: number | null;
  }[];
  news: {
    alerts: { id: string; title: string; kind: string; created: string }[];
    /** Files new or changed in the last 7 days, and how many of them in the person's own projects. */
    new_files: number;
    new_in_mine: number;
    scans_without_text: number;
    scan_folders: string[];
    first_scan: string | null;
  };
  projects: { id: string; number: string; name: string; phase: string | null; new: number }[];
}

export const startPage = () => get<StartData>('/api/start');
