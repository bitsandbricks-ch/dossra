/**
 * Calls for the norm register (/api/norms*): number, edition, status, the office's own notes and a link to the
 * publisher. An entry's full text is kept only when "Volltext im Index" is on for it (docs/grundlagen.md).
 */
import { ApiError, del, get, patch, post, put } from '../../api';

export const NORM_STATUSES = ['gültig', 'wird ersetzt', 'ersetzt', 'zurückgezogen', 'Entwurf'] as const;

/** The Grundlagen packs (board "Idee 14"), in list order. Keys as the server stores them. */
export const PACKS = [
  { key: 'bau_ch', label: 'Bau CH', chip: 'Bau CH' },
  { key: 'recht_ch', label: 'Recht CH', chip: 'Recht CH' },
  { key: 'technik', label: 'Technik', chip: 'Technik' },
  { key: 'eu_recht', label: 'Recht EU', chip: 'Recht EU' },
  { key: 'audit', label: 'Audit und Managementsysteme', chip: 'Audit' },
  { key: 'it', label: 'IT und Informationssicherheit', chip: 'IT' },
  { key: 'eigene', label: 'Eigene Vorgaben', chip: 'Eigene' },
  { key: 'vertraege', label: 'Verträge und Fristen', chip: 'Verträge' },
] as const;

export type PackKey = (typeof PACKS)[number]['key'];

export const packOf = (key: string) => PACKS.find((p) => p.key === key);

export interface NormSection {
  ziffer: string;
  titel?: string;
  /** The office's own words, never quoted norm text. */
  notiz?: string;
}

/** One row of the register, as /api/norms returns it. */
export interface Norm {
  id: string;
  code: string;
  edition: string;
  title: string;
  publisher: string;
  status: string;
  valid_from: string | null;
  replaced_by_id: string | null;
  topics: string[];
  keywords: string[];
  sections: NormSection[];
  viewer_url: string | null;
  office_note: string | null;
  /** True once someone in the office checked number, edition and status against the publisher's catalogue. */
  verified: boolean;
  updated: string | null;
  /** Grundlagen pack, see PACKS. */
  pack: string;
  /**
   * 'index': the full text is in Dossra's index (searchable, cited by page); 'volltext': it can be opened (public link
   * or office file); 'register': the register entry only.
   */
  text: TextMode;
  full_text_url: string | null;
  file_path: string | null;
  /** Contracts: last day to give notice or act. */
  deadline: string | null;
  /** A paid standard (SIA, SN, EN, ISO, DIN): full text only from the office's own copy. */
  paid: boolean;
  /** "Volltext im Index" switch. Off keeps the link and deletes the stored text. */
  text_indexed: boolean;
  /** Where the text comes from and on what terms. */
  licence_note: string | null;
  text_status: 'wartet' | 'geladen' | 'fehler' | null;
  text_error: string | null;
  text_pages: number;
  text_loaded_at: string | null;
  /** File name of the office's own PDF uploaded in Dossra, if any. */
  upload_name: string | null;
}

export type TextMode = 'index' | 'volltext' | 'register';

/** A list row: also how many projects work to this edition. */
export interface NormRow extends Norm {
  projects: number;
}

export interface NormDetail extends Norm {
  projects: { id: string; number: string; name: string; status: string }[];
  editions: { id: string; edition: string; status: string }[];
}

/** What the create and edit forms send. */
export interface NormInput {
  code?: string;
  edition?: string;
  title?: string;
  publisher?: string;
  status?: string;
  valid_from?: string | null;
  topics?: string[];
  keywords?: string[];
  sections?: NormSection[];
  viewer_url?: string | null;
  office_note?: string | null;
  verified?: boolean;
  pack?: string | null;
  full_text_url?: string | null;
  file_path?: string | null;
  deadline?: string | null;
  text_indexed?: boolean;
  licence_note?: string | null;
}

export interface NormFilter {
  q?: string;
  status?: string | null;
  publisher?: string | null;
}

export const listNorms = (f: NormFilter = {}) => get<NormRow[]>('/api/norms', { q: f.q, status: f.status, publisher: f.publisher });
export const getNorm = (id: string) => get<NormDetail>(`/api/norms/${encodeURIComponent(id)}`);
export const createNorm = (body: NormInput) => post<Norm>('/api/norms', body);
export const updateNorm = (id: string, body: NormInput) => patch<Norm>(`/api/norms/${encodeURIComponent(id)}`, body);
export const deleteNorm = (id: string) => del<void>(`/api/norms/${encodeURIComponent(id)}`);
export const newEdition = (id: string, body: { edition: string; valid_from?: string | null; title?: string | null }) =>
  post<Norm>(`/api/norms/${encodeURIComponent(id)}/new-edition`, body);

/** POST a file as a form. The shared client only sends JSON, so uploads use fetch with a form directly. */
async function postFile<T>(url: string, file: File, failed: string): Promise<T> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(url, { method: 'POST', credentials: 'same-origin', body: form });
  if (!res.ok) {
    let message = failed;
    try {
      const data = await res.json();
      if (typeof data?.detail === 'string') message = data.detail;
    } catch {
      // not JSON: keep the default text
    }
    throw new ApiError(res.status, message);
  }
  return res.json();
}

/** Upload a CSV register (columns: code, edition, title, publisher, status, viewer_url, topics, keywords). */
export const importCsv = (file: File) => postFile<{ imported: number }>('/api/norms/import', file, 'Der Import hat nicht geklappt.');

/** The office's own PDF of an entry: kept in Dossra's data folder, its text goes into the index. */
export const uploadCopy = (id: string, file: File) =>
  postFile<Norm>(`/api/norms/${encodeURIComponent(id)}/datei`, file, 'Das Hochladen hat nicht geklappt.');
export const deleteCopy = (id: string) => del<Norm>(`/api/norms/${encodeURIComponent(id)}/datei`);

/** A file or folder on the NAS for "Mit NAS verknüpfen" (only what you may see). */
export interface NasPath {
  path: string;
  kind: 'datei' | 'ordner';
  files: number;
}
export const nasPaths = (q: string) => get<NasPath[]>('/api/grundlagen-pfade', { q });

/** One row of the Grundlagen list (/api/grundlagen). */
export interface GrundlageRow {
  id: string;
  code: string;
  edition: string;
  title: string;
  publisher: string;
  pack: string;
  status: string;
  text: TextMode;
  verified: boolean;
  /** How many of your files mention the number (your NAS permissions apply). */
  cited: number;
  /** One line under the title: a deadline coming up or the newest open alert. */
  note: string | null;
  deadline: string | null;
}

export interface GrundlagenList {
  /** Entries under the current text, status and "zitiert" filter, before the pack filter. */
  total: number;
  packs: Record<string, number>;
  /** Providers (publishers: SIA, VKF, Fedlex, a canton ...) in the chosen pack, with their counts. */
  publishers: Record<string, number>;
  rows: GrundlageRow[];
}

export interface GrundlageDetail extends Norm {
  pack_label: string;
  /** "fedlex.admin.ch", "Büroablage" or the publisher's site. */
  source: string | null;
  /** The office's own file holding the full text, when you may see it. */
  file_id: string | null;
  /** A linked NAS folder, with how many of its files you may see. */
  folder: { path: string; source_id: string; files: number } | null;
  /** Where to open the uploaded copy. */
  upload_url: string | null;
  /** The PDF to show inline: the uploaded copy, or the kept copy of the public link while the text is indexed. */
  document_url: string | null;
  /** NAS files the indexed text was read from (linked file or folder), only those you may see. */
  text_files: { id: string; name: string; path: string; pages: number }[];
  previous: string | null;
  newer: { id: string; edition: string } | null;
  cited: { count: number; files: { id: string; name: string; file_name: string; ext: string; where: string; page: number | null }[] };
  alerts: { id: string; title: string; kind: string }[];
  note: string | null;
  watched: boolean;
}

export interface GrundlagenFilter {
  paket?: string | null;
  status?: string | null;
  zitiert?: string | null;
  herausgeber?: string | null;
  q?: string | null;
}

export const listGrundlagen = (f: GrundlagenFilter = {}) =>
  get<GrundlagenList>('/api/grundlagen', { paket: f.paket, status: f.status, zitiert: f.zitiert, herausgeber: f.herausgeber, q: f.q });
export const getGrundlage = (id: string) => get<GrundlageDetail>(`/api/grundlagen/${encodeURIComponent(id)}`);
export const getGrundlagenSettings = () => get<{ paid_full_text: boolean }>('/api/grundlagen-einstellungen');
export const saveGrundlagenSettings = (body: { paid_full_text: boolean }) =>
  put<{ paid_full_text: boolean }>('/api/grundlagen-einstellungen', body);
/** The full text Dossra holds, page by page (pages from NAS files only if you may see them). */
export interface EntryPages {
  total: number;
  hidden: number;
  edition: string;
  pages: { no: number; label: string; text: string; file_id: string | null }[];
}
export const entryPages = (id: string, von = 1, anzahl = 20) =>
  get<EntryPages>(`/api/grundlagen/${encodeURIComponent(id)}/seiten`, { von, anzahl });
export const watchEntry = (body: { name: string; url: string; norm_id: string }) => post<{ id: string }>('/api/watches', body);

/** "SIA 358" + "2010" -> "SIA 358:2010" (brand guide). */
export const normLabel = (n: { code: string; edition: string | null }) => (n.edition ? `${n.code}:${n.edition}` : n.code);

/** "Holz; Brandschutz, Fassade" -> ["Holz", "Brandschutz", "Fassade"]. */
export function splitList(s: string): string[] {
  return s.split(/[;,]/).map((x) => x.trim()).filter(Boolean);
}
