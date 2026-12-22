/**
 * Calls for saved searches (/api/saved-searches). A saved search keeps the query and its filters,
 * never results: opening one runs the search with your own NAS groups.
 */
import { del, get, patch, post } from '../../api';

/** privat = only me, gruppe = a team (NAS group), projekt = everyone in a project, buero = the whole office. */
export type Scope = 'privat' | 'gruppe' | 'projekt' | 'buero';

export interface SavedSearch {
  id: string;
  name: string;
  query: string;
  /** File type filter keys of the search page (pages/search/filters.ts), e.g. ["pdf", "word"]. Empty = all types. */
  types: string[];
  scope: Scope;
  /** The NAS group for scope "gruppe". */
  group_name: string | null;
  /** Project filter; with scope "projekt" also the project it belongs to. */
  project: { id: string; number: string; name: string } | null;
  owner: string | null;
  mine: boolean;
  can_edit: boolean;
  created: string;
  updated: string;
}

export interface SavedSearchInput {
  name: string;
  query: string;
  types: string[];
  scope: Scope;
  group_name: string | null;
  project_id: string | null;
}

/** Where the signed-in person may save. */
export interface SaveOptions {
  buero: boolean;
  groups: string[];
  projects: { id: string; number: string; name: string }[];
}

const BASE = '/api/saved-searches';

export const listSaved = (filter?: { scope?: Scope; projekt?: string }) => get<SavedSearch[]>(BASE, { ...filter });
export const saveOptions = () => get<SaveOptions>(`${BASE}/options`);
export const createSaved = (body: SavedSearchInput) => post<SavedSearch>(BASE, body);
export const updateSaved = (id: string, body: Partial<SavedSearchInput>) =>
  patch<SavedSearch>(`${BASE}/${encodeURIComponent(id)}`, body);
export const deleteSaved = (id: string) => del<void>(`${BASE}/${encodeURIComponent(id)}`);
/** Opened: the Start page counts this search's new files from now on. */
export const markSeen = (id: string) => post<void>(`${BASE}/${encodeURIComponent(id)}/seen`).catch(() => undefined);
