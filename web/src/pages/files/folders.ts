/**
 * The folder browser (Idee 7, /dateien and /dateien/ordner/<source id>?pfad=…) and links into it.
 * The server builds everything from the index, filtered by the person's NAS groups: a folder the NAS hides never
 * shows up, and asking for one answers 404 like a folder that does not exist.
 */
import { get, withParams } from '../../api';

export interface FolderSource {
  id: string;
  name: string;
  /** Files this person may see in the source. */
  files: number;
}

export interface Subfolder {
  name: string;
  path: string;
  files: number;
}

export interface FolderFile {
  id: string;
  name: string;
  title: string | null;
  ext: string;
  size: number;
  modified: string;
  pages: number;
  ocr: boolean;
  open_url: string | null;
  text_searched: boolean;
  /** Why the text is not searchable ("Nur Name durchsuchbar", …), or null. */
  text_note: string | null;
}

export interface Folder {
  source: { id: string; name: string };
  /** Path below the source root; "" is the root. */
  path: string;
  /** The way down: the root, then each folder to this one, each with its subfolders (for the tree). */
  levels: { path: string; folders: Subfolder[] }[];
  project: { id: string; number: string; name: string } | null;
  /** Files directly in this folder, by name. */
  files: FolderFile[];
  more_files: boolean;
}

export const folderSources = () => get<{ sources: FolderSource[] }>('/api/folders');
export const folder = (sourceId: string, path: string, signal?: AbortSignal) =>
  get<Folder>(`/api/folders/${encodeURIComponent(sourceId)}`, { pfad: path || null }, signal);

/** Address of a folder in the browser. `datei` marks the file you came from; `q` keeps the search. */
export function folderHref(sourceId: string, path: string, opts: { datei?: string | null; q?: string | null } = {}): string {
  return withParams(`/dateien/ordner/${encodeURIComponent(sourceId)}`, { pfad: path || null, datei: opts.datei ?? null,
    q: opts.q || null });
}

/** "A/B/c.pdf" -> "A/B"; a file at the root -> "". */
export const folderOf = (path: string) => (path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '');

/** The folders of a path, each with the path to it: "A/B" -> [{A, "A"}, {B, "A/B"}]. */
export function crumbs(path: string): { name: string; path: string }[] {
  const parts = path.split('/').filter(Boolean);
  return parts.map((name, i) => ({ name, path: parts.slice(0, i + 1).join('/') }));
}
