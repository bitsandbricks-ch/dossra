/**
 * Calls for the file details page (/api/files/*). Every call answers 404 for a file the NAS hides from this person.
 */
import { get, withParams } from '../../api';
import type { TagRef } from '../tags/api';

export interface FileDetails {
  id: string;
  name: string;
  title: string | null;
  ext: string;
  size: number;
  modified: string;
  /** Path below the source root, e.g. "Projekte/2401_Muster/Plaene/grundriss.pdf". */
  path: string;
  folder: string;
  source: { id: string; name: string; provider: string } | null;
  /** smb://… address to open the file on a Mac, when the source has one. */
  open_url: string | null;
  project: { id: string; number: string; name: string; phase: string | null } | null;
  /** pending, processing, indexed, error or skipped. */
  status: string;
  /** Why a file could not be read (German), or null. */
  note: string | null;
  /** True once Dossra has read text from the file; otherwise the search in the file is hidden. */
  searchable: boolean;
  /** The text came from OCR (a scan). */
  ocr: boolean;
  page_count: number;
  indexed_at: string | null;
  /** Facts for the details panel, read with the file (backend extract/meta.py). Missing keys = unknown. */
  meta?: FileMeta;
  /** NAS groups that may open the file ("alle" = everyone signed in). */
  visible_to?: string[];
  /** Other files with the same content that the viewer can see. */
  copies?: number;
  /** Tags people put on the file, in the order of the tree. */
  tags?: TagRef[];
  preview: {
    /** pdf: pdf.js; model: IFC in 3D; drawing: DXF as SVG; image: as it is; text: the extracted text page by page. */
    kind: 'pdf' | 'model' | 'drawing' | 'image' | 'video' | 'text';
    /** For pdf: the original file, or a PDF that LibreOffice made from a Word, Excel or PowerPoint file. */
    source: 'original' | 'converted' | null;
    /** false while a converted PDF has not been made yet (the first view takes a few seconds). */
    ready: boolean;
  };
}

/** Keys as in backend/src/dossra/extract/meta.py. */
export interface FileMeta {
  author?: string; last_modified_by?: string; program?: string; created?: string; revision?: string;
  words?: number; language?: string;
  page_format?: string; plan_number?: string; scale?: string; plan_index?: string;
  comments?: number; tracked_changes?: boolean;
  sheets?: string[]; rows?: number; formulas?: number; external_links?: number;
  slides?: number; notes?: number; slide_titles?: string[];
  ocr_pages?: string[]; uncertain_pages?: string[];
  pixels?: string; camera?: string; lens?: string; exposure?: string; taken?: string; gps?: string; duration?: number;
  schema?: string; project?: string; building?: string; storeys?: number; elements?: number; element_types?: string[]; spaces?: number;
  layers?: number; layer_names?: string[]; units?: string; version?: string; blocks?: string[];
  sender?: string; recipients?: string[]; subject?: string; sent?: string; attachments?: string[];
  files?: number; folders?: number; unpacked_bytes?: number; contents?: string[];
  columns?: number; column_names?: string[]; encoding?: string; delimiter?: string;
}

export interface FilePageHit {
  no: number;
  label: string;
  count: number;
  /** Escaped text with the match in <b>…</b>; turn into React text with snippetParts(). */
  snippet: string;
}

export interface FileSearchResult {
  query: string;
  terms: string[];
  matches: number;
  pages: FilePageHit[];
}

export interface PageText {
  no: number;
  label: string | null;
  text: string;
}

const base = (id: string) => `/api/files/${encodeURIComponent(id)}`;

export const fileDetails = (id: string) => get<FileDetails>(base(id));
export const searchInFile = (id: string, q: string, signal?: AbortSignal) =>
  get<FileSearchResult>(`${base(id)}/search`, { q }, signal);
/** Extracted text of one page (existing documents API). */
export const pageText = (id: string, no: number) => get<PageText>(`/api/documents/${encodeURIComponent(id)}/pages/${no}`);
export const previewUrl = (id: string) => `${base(id)}/preview`;
/** The small picture on the result card; 404 when the file has none. */
export const thumbUrl = (id: string) => `${base(id)}/thumb`;
export const downloadUrl = (id: string) => `${base(id)}/download`;

/** Address of this page, for links from the search page: /dateien/<id>?q=holz&seite=3 */
export function fileHref(id: string, q?: string | null, page?: number | null): string {
  return withParams(`/dateien/${encodeURIComponent(id)}`, { q: q || null, seite: page ?? null });
}
