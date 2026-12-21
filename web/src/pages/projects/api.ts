/**
 * Calls for the Projekte pages (/api/projects*). Built on the helpers in src/api.ts.
 *
 * Rule from the server: a project never shows what the NAS hides. Linked folders the person cannot
 * see come back only as a count (`hidden_folders`), and the folder picker lists only folders with
 * files the person may open. Admins do not bypass this.
 */
import { del, get, patch, post, put } from '../../api';

export type ProjectStatus = 'aktiv' | 'abgeschlossen' | 'archiviert';
/** buero = everyone in the office sees it; mitglieder = only members and admins. */
export type Visibility = 'buero' | 'mitglieder';
/** leitung may change the project; mitarbeit and lesen may see it and search in it. */
export type MemberRole = 'leitung' | 'mitarbeit' | 'lesen';

export const STATUS_LABEL: Record<ProjectStatus, string> = {
  aktiv: 'Aktiv',
  abgeschlossen: 'Abgeschlossen',
  archiviert: 'Archiviert',
};

export const ROLE_LABEL: Record<MemberRole, string> = {
  leitung: 'Projektleitung',
  mitarbeit: 'Mitarbeit',
  lesen: 'Nur lesen',
};

export const VISIBILITY_LABEL: Record<Visibility, string> = {
  buero: 'Ganzes Büro',
  mitglieder: 'Nur Mitglieder',
};

/**
 * Project types (board "Idee 22"). The type decides which module parts (tabs) a project shows. "allgemein" is Basis
 * and always there; every other type needs its module in the licence. Server: backend/src/dossra/modules/project_types.py.
 */
export type ProjectTypeId = 'allgemein' | 'architektur' | 'ingenieur' | 'immobilien' | 'tech' | 'treuhand' | 'privat';
/** Module parts a type can add to a project. Only the Grundstück tab is built so far. */
export type ProjectPart = 'grundstueck';

export interface ProjectTypeOption {
  id: ProjectTypeId;
  label: string;
  hint: string;
  module: string | null;
  parts: ProjectPart[];
  /** Module state: active, trial, grace, expired, not_licensed ("active" for Allgemein). */
  state: string;
  /** "Test, noch 23 Tage" and the like; null for Allgemein. */
  state_label: string | null;
  /** May be picked for a new project. */
  selectable: boolean;
  /** Is or was in the licence. Types that never were stay out of the picker. */
  licensed: boolean;
}

export interface ProjectTypes {
  types: ProjectTypeOption[];
  /** The type a new project starts with (from the office's preset). */
  default: ProjectTypeId;
}

/** What a project of its type shows. writable false = the module ended: tabs stay, read-only. */
export interface ProjectTypeInfo {
  id: ProjectTypeId;
  label: string;
  parts: ProjectPart[];
  writable: boolean;
}

export interface ProjectSummary {
  id: string;
  number: string;
  name: string;
  type: ProjectTypeId;
  type_label: string;
  phase: string | null;
  status: ProjectStatus;
  municipality: string | null;
  canton: string | null;
  tags: string[];
  visibility: Visibility;
}

export interface LinkedFolder {
  id: string;
  source_id: string;
  source: string | null;
  path: string;
  /** Files in it that the signed-in person may see. */
  files: number;
}

export interface Member {
  user_id: string;
  name: string;
  email: string;
  role: MemberRole;
}

export interface ProjectNorm {
  id: string;
  code: string;
  edition: string;
  title: string;
  status: string;
  note: string | null;
}

export interface ProjectAlert {
  id: string;
  title: string;
  body: string | null;
  created: string;
}

export interface ProjectDetail extends ProjectSummary {
  address: string | null;
  egrid: string | null;
  description: string | null;
  folders: LinkedFolder[];
  /** Linked folders this person cannot see on the NAS: no name, no path, only the count. */
  hidden_folders: number;
  members: Member[];
  norms: ProjectNorm[];
  alerts: ProjectAlert[];
  my_role: MemberRole | null;
  can_edit: boolean;
  type_info: ProjectTypeInfo;
}

/** The fields of the create and edit form. */
export interface ProjectInput {
  number: string;
  name: string;
  type: ProjectTypeId | null;
  phase: string | null;
  status: ProjectStatus;
  address: string | null;
  municipality: string | null;
  canton: string | null;
  egrid: string | null;
  tags: string[];
  visibility: Visibility;
  description: string | null;
}

export interface FolderOptions {
  sources: { id: string; name: string }[];
  path: string;
  folders: { name: string; path: string; files: number }[];
  /** Visible files in `path` and below. */
  files: number;
}

export interface Person {
  id: string;
  name: string;
  email: string;
}

export interface NormOption {
  id: string;
  code: string;
  edition: string;
  title: string;
  status: string;
}

const base = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const listProjects = (params: { q?: string; status?: string; typ?: string }) => get<ProjectSummary[]>('/api/projects', params);
export const projectTypes = () => get<ProjectTypes>('/api/projects/types');
export const getProject = (id: string) => get<ProjectDetail>(base(id));
export const createProject = (body: ProjectInput) => post<ProjectSummary>('/api/projects', body);
export const updateProject = (id: string, body: Partial<ProjectInput>) => patch<ProjectSummary>(base(id), body);
export const deleteProject = (id: string) => del<void>(base(id));

export const folderOptions = (id: string, sourceId?: string | null, path?: string) =>
  get<FolderOptions>(`${base(id)}/folder-options`, { source_id: sourceId, path });
export const linkFolder = (id: string, sourceId: string, path: string) =>
  post<{ id: string; path: string }>(`${base(id)}/folders`, { source_id: sourceId, path_prefix: path });
export const unlinkFolder = (id: string, folderId: string) => del<void>(`${base(id)}/folders/${encodeURIComponent(folderId)}`);

export const listPeople = (id: string) => get<Person[]>(`${base(id)}/people`);
export const setMember = (id: string, userId: string, role: MemberRole) => put<{ ok: boolean }>(`${base(id)}/members`, { user_id: userId, role });
export const removeMember = (id: string, userId: string) => del<void>(`${base(id)}/members/${encodeURIComponent(userId)}`);

/** The norm register (all entries; register only, never norm text). */
export const listNorms = (q?: string) => get<NormOption[]>('/api/norms', { q });
export const linkNorm = (id: string, normId: string, note: string | null) => put<{ ok: boolean }>(`${base(id)}/norms`, { norm_id: normId, note });
export const unlinkNorm = (id: string, normId: string) => del<void>(`${base(id)}/norms/${encodeURIComponent(normId)}`);

// --- Grundstück tab (/api/projects/{id}/grundstueck) ---------------------------------------------------------------

/** laeuft: being fetched; fertig: data there; fehler; keine_adresse: project has no address or EGRID; aus: outbound off;
 * modul_aus: the project type's module ended before anything was fetched. */
export type SiteStatus = 'laeuft' | 'fertig' | 'fehler' | 'keine_adresse' | 'aus' | 'modul_aus';

export interface SiteTheme {
  code: string;
  name: string;
  affected: boolean;
  summary?: string;
}

export interface SiteBuilding {
  egid: string;
  address: string;
  year: number | null;
  flats: number | null;
  floors: number | null;
  category: string | null;
  heating: string | null;
}

export interface SiteData {
  location: { label: string; e: number; n: number };
  parcel: { number: string | null; egrid: string | null; municipality: string | null; canton: string | null; area: number | null; polygon: number[][] | null };
  zone: { code: string | null; label: string | null; documents: { title: string; url: string }[]; source: string | null };
  oereb: { service: string | null; created: string | null; es: string | null; themes: SiteTheme[] } | null;
  buildings: SiteBuilding[];
  height: number | null;
  solar: { class: number; label: string; mwh: number | null } | null;
  /** Seismic ground class A to F (SIA 261). */
  ground_class: string | null;
  map?: { bbox: number[]; credits: Record<string, string>; layers: string[] };
  notes: string[];
}

export interface SiteInfo {
  status: SiteStatus;
  query: string | null;
  error: string | null;
  fetched_at: string | null;
  data: SiteData | null;
  search: { zone: string | null; es: string | null; egrid: string | null; parzelle: string | null; baugrundklasse: string | null } | null;
  oereb_pdf: { name: string; at: string } | null;
  baudaten: { icon: string; title: string; detail: string; url: string }[];
  outbound: boolean;
  /** false: the type's module ended. Stored data stays readable; no new fetch, no new ÖREB PDF. */
  writable: boolean;
}

const siteUrl = (id: string) => `/api/projects/${encodeURIComponent(id)}/grundstueck`;
export const getSite = (id: string) => get<SiteInfo>(siteUrl(id));
export const refreshSite = (id: string) => post<SiteInfo>(`${siteUrl(id)}/aktualisieren`);
export const fetchOerebPdf = (id: string) => post<SiteInfo>(`${siteUrl(id)}/oereb-pdf`);
export const oerebPdfUrl = (id: string) => `${siteUrl(id)}/oereb-pdf`;
export const siteMapUrl = (id: string, layer: string, stamp: string | null) =>
  `${siteUrl(id)}/karte/${layer}${stamp ? `?v=${encodeURIComponent(stamp)}` : ''}`;
