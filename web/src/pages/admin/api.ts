/**
 * Calls for the System pages (/api/admin/*). Admins only: the server answers 403 to everyone else.
 * Passwords and other secrets are write-only: the server never sends them back, only whether one is set.
 */
import { del, get, patch, post, put, withParams } from '../../api';
import type { AreaKey, ContentKey, Features, PresetKey } from '../../features';

// ── People ──────────────────────────────────────────────────────────────────

export interface AdminUser {
  id: string;
  email: string;
  name: string;
  role: 'admin' | 'member';
  nas_groups: string[];
  active: boolean;
  last_login: string | null;
}

export interface UserInput {
  email?: string;
  name?: string;
  role?: 'admin' | 'member';
  nas_groups?: string[];
  active?: boolean;
  /** Only sent when it changes. At least 10 characters. */
  password?: string;
}

export const listUsers = () => get<AdminUser[]>('/api/admin/users');
export const createUser = (u: UserInput) => post<AdminUser>('/api/admin/users', u);
export const updateUser = (id: string, u: UserInput) => patch<AdminUser>(`/api/admin/users/${id}`, u);
/** Every NAS group name in use (people, rules, sources), for the pickers. */
export const listGroups = () => get<string[]>('/api/admin/groups');

// ── Connectors and sources ──────────────────────────────────────────────────

/** A JSON schema property as pydantic writes it. Only the parts the form uses. */
export interface SchemaProperty {
  type?: string;
  title?: string;
  description?: string;
  default?: unknown;
  items?: { type?: string };
  anyOf?: { type?: string }[];
  enum?: string[];
  format?: string;
}

export interface SettingsSchema {
  properties?: Record<string, SchemaProperty>;
  required?: string[];
}

export interface SecretField {
  key: string;
  label: string;
  required: boolean;
  help: string | null;
}

export interface Provider {
  id: string;
  name: string;
  description: string;
  version: string;
  capabilities: string[];
  secrets: SecretField[];
  source_permissions: boolean;
  settings_schema: SettingsSchema;
}

export interface Source {
  id: string;
  name: string;
  provider_id: string;
  provider: string;
  settings: Record<string, unknown>;
  /** Which secrets are stored. Never their values. */
  secrets: { key: string; label: string; set: boolean }[];
  default_groups: string[];
  ocr_enabled: boolean;
  /** OCR for text in pictures. Off: images are indexed by their metadata only. */
  ocr_images: boolean;
  enabled: boolean;
  last_sync: string | null;
  status: string | null;
  files: number;
  indexed: number;
  errors: number;
  /** Where it points, e.g. smb://nas/Projekte (Idee 24). */
  address: string;
  /** The state in plain German, from the last sync or test. */
  state_state: 'ok' | 'error' | 'paused' | 'never';
  state_text: string;
  state_hint: string | null;
  /** Number of folder rules. */
  rules: number;
}

export interface SourceRun {
  id: string;
  status: string;
  /** null while waiting or running. */
  ok: boolean | null;
  text: string;
  at: string;
}

export interface SourceDetail extends Source {
  runs: SourceRun[];
  next_run: { at: string; every_seconds: number | null; cron: string | null } | null;
}

export interface SourceInput {
  name: string;
  provider_id: string;
  settings: Record<string, unknown>;
  /** Empty values keep the stored secret. */
  secrets: Record<string, string>;
  default_groups: string[];
  ocr_enabled: boolean;
  /** OCR for text in pictures. Off: images are indexed by their metadata only. */
  ocr_images: boolean;
  enabled: boolean;
}

export interface CheckResult {
  ok: boolean;
  detail: string | null;
}

export const listProviders = () => get<Provider[]>('/api/admin/providers');
export const listSources = () => get<Source[]>('/api/admin/sources');
export const getSource = (id: string) => get<SourceDetail>(`/api/admin/sources/${id}`);
/** A copy with other settings (e.g. another share). Password, groups, OCR and exclusions come along. */
export const duplicateSource = (id: string, body: { name: string; settings: Record<string, unknown>; copy_rules: boolean; sync?: boolean }) =>
  post<Source & { queued: boolean }>(`/api/admin/sources/${id}/duplicate`, body);
export interface ContentFolder { name: string; path: string; files: number; problems: number; modified: string | null }
export interface ContentFile {
  id: string; name: string; ext: string; size: number; modified: string;
  /** Subfolder below the open folder (only with a filter set), '' when directly in it. */
  folder: string;
  /** indexed: text in the index; names: only name and data; waiting; problem. */
  state: 'indexed' | 'names' | 'waiting' | 'problem';
  label: string;
  detail: string;
}
export interface SourceContent {
  source: { id: string; name: string };
  path: string;
  totals: { files: number; indexed: number; waiting: number; names: number; problems: number; folders: number; hidden: number };
  types: { ext: string; files: number }[];
  levels: { path: string; folders: ContentFolder[] }[];
  files: ContentFile[];
  in_folder: number;
  /** True when a filter is set: files come from the subfolders too. */
  deep: boolean;
  offset: number;
  more: boolean;
}
/** What Dossra holds of a source, folder by folder (board "Idee 5"). */
export const sourceContent = (id: string, params: { pfad?: string; zustand?: string; typ?: string; geaendert?: string; name?: string; offset?: number }) =>
  get<SourceContent>(`/api/admin/sources/${id}/content`, params);
export const createSource = (s: SourceInput) => post<Source>('/api/admin/sources', s);
export const updateSource = (id: string, s: Partial<SourceInput>) => patch<Source>(`/api/admin/sources/${id}`, s);
export const deleteSource = (id: string) => del<void>(`/api/admin/sources/${id}`);
/** Test the saved connection. */
export const testSource = (id: string) => post<CheckResult>(`/api/admin/sources/${id}/test`);
/** Test settings from the form before saving. With `source_id`, empty secrets use the stored ones. */
export const checkSource = (body: { provider_id: string; settings: Record<string, unknown>; secrets: Record<string, string>; source_id?: string }) =>
  post<CheckResult>('/api/admin/sources/check', body);
export const syncSource = (id: string) => post<{ job_id: string | null; queued: boolean }>(`/api/admin/sources/${id}/sync`);
export const sourceErrors = (id: string) => get<{ id: string; path: string; error: string | null }[]>(`/api/admin/sources/${id}/errors`);
/** Subfolders Dossra has seen in the last sync (empty before the first sync). */
export const sourceFolders = (id: string, parent = '') =>
  get<{ path: string; name: string; files: number }[]>(`/api/admin/sources/${id}/folders`, { parent });

// ── Folder rules ────────────────────────────────────────────────────────────

export interface Rule {
  id: string;
  source_id: string;
  path: string;
  groups: string[];
  note: string | null;
}

export const listRules = (sourceId: string) => get<Rule[]>('/api/admin/rules', { source_id: sourceId });
/** Create or replace the rule for this folder. */
export const putRule = (r: { source_id: string; path_prefix: string; groups: string[]; note?: string | null }) =>
  put<{ id: string }>('/api/admin/rules', r);
export const deleteRule = (id: string) => del<void>(`/api/admin/rules/${id}`);

// ── Jobs, schedules, index ──────────────────────────────────────────────────

export interface JobStep {
  name: string;
  state: 'running' | 'done' | 'failed';
}

/** One job as the Aufgaben page shows it (backend: api/admin_jobs.py). */
export interface Job {
  id: string;
  kind: string;
  status: string;
  /** running, waiting, waiting_same, waiting_rebuild, retry, succeeded, succeeded_hints, dead, cancelled, merged */
  state: string;
  /** One line about where the job is (German). */
  stand: string | null;
  target: string | null;
  source_id: string | null;
  by: string;
  attempts: number;
  max_attempts: number;
  merged: number;
  warnings: number;
  done: number | null;
  total: number | null;
  steps: JobStep[];
  created: string;
  run_after: string;
  started: string | null;
  finished: string | null;
  error: string | null;
  result: unknown;
}

export interface JobLogLine {
  ts: string;
  attempt: number;
  level: 'info' | 'warning' | 'error';
  event: string | null;
  message: string;
}

export interface JobDetail extends Job {
  log: JobLogLine[];
}

export interface JobList {
  jobs: Job[];
  counts: { running: number; waiting: number; retry: number; dead: number };
}

export interface Schedule {
  id: string;
  operation: string;
  label: string;
  interval_seconds: number | null;
  /** Read in `timezone` (the office's, Europe/Zurich). */
  cron: string | null;
  timezone: string;
  enabled: boolean;
  next_run: string;
  last_run: string | null;
  status: string | null;
}

export interface SystemStatus {
  jobs: Record<string, number>;
  /** Files of all sources by reading state (from the database). Every file is findable by name from its first sync. */
  files: { total: number; indexed: number; pending: number; error: number };
  /** Entries in the search index: one per page, slide, sheet and norm, so more than the number of files. */
  index_docs: number;
  handlers: string[];
}

export const listJobs = (view: 'now' | 'history', status?: string) =>
  get<JobList>('/api/admin/jobs', { view, status, limit: 200 });
export const getJob = (id: string) => get<JobDetail>(`/api/admin/jobs/${id}`);
export const jobLogUrl = (id: string) => `/api/admin/jobs/${id}/log.txt`;
export const cancelJob = (id: string) => post<{ ok: boolean }>(`/api/admin/jobs/${id}/cancel`);
export const retryJob = (id: string) => post<{ ok: boolean }>(`/api/admin/jobs/${id}/retry`);
export const listSchedules = () => get<Schedule[]>('/api/admin/schedules');
export const updateSchedule = (id: string, body: { enabled?: boolean; interval_seconds?: number | null; cron?: string | null }) =>
  patch<Schedule>(`/api/admin/schedules/${id}`, body);
export const runSchedule = (id: string) => post<{ job_id: string | null; queued: boolean }>(`/api/admin/schedules/${id}/run`);
export const rebuildIndex = () => post<{ queued: boolean }>('/api/admin/index/rebuild');
export const systemStatus = () => get<SystemStatus>('/api/admin/status');

// ── Doppelte Dateien (/admin/doppelte) ──────────────────────────────────────

export interface DuplicateFile {
  id: string;
  source: string;
  path: string;
  name: string;
  modified: string;
  open_url: string | null;
  /** The oldest file of the group. */
  original: boolean;
}

export interface DuplicateGroup {
  sha256: string;
  name: string;
  ext: string;
  size: number;
  count: number;
  /** Bytes the copies take twice: size × (count − 1). */
  wasted: number;
  files: DuplicateFile[];
}

export interface DuplicateFilters {
  source?: string | null;
  min_mb?: number | null;
  typ?: string[];
  projekt?: string | null;
  sort?: 'platz' | 'anzahl' | 'name';
}

export interface DuplicateList {
  totals: { groups: number; extra_files: number; wasted: number; archive: number; share: number };
  /** Files Dossra has not hashed yet (indexed before hashes existed). */
  missing_hash: number;
  hashing: boolean;
  groups: DuplicateGroup[];
  options: {
    sources: { id: string; name: string }[];
    types: string[];
    projects: { id: string; number: string; name: string }[];
  };
}

function duplicateParams(f: DuplicateFilters) {
  return {
    source: f.source ?? undefined,
    min_mb: f.min_mb ?? undefined,
    typ: f.typ?.length ? f.typ.join(',') : undefined,
    projekt: f.projekt ?? undefined,
    sort: f.sort && f.sort !== 'platz' ? f.sort : undefined,
  };
}

export const listDuplicates = (f: DuplicateFilters, limit = 50) =>
  get<DuplicateList>('/api/admin/duplicates', { ...duplicateParams(f), limit });
export const duplicatesCsvUrl = (f: DuplicateFilters) => withParams('/api/admin/duplicates.csv', duplicateParams(f));
export const hashMissing = () => post<{ queued: boolean; job_id: string | null }>('/api/admin/duplicates/hash');

// ── Daten aus Bund und Kantonen (board "Idee 17") ───────────────────────────

export interface DataAccess {
  key: 'download' | 'kartendienst' | 'fair_use' | 'anfrage';
  label: string;
  icon: string;
}

export interface DataPart {
  key: string;
  name: string;
  description: string;
  source: string;
  access: DataAccess;
  /** What the source's terms say, and where we read them. */
  terms: string;
  terms_url: string;
  /** feed: fetched and stored; link: searched elsewhere; later: per parcel; pending: access not yet cleared. */
  mode: 'feed' | 'site' | 'link' | 'later' | 'pending';
  own_search: boolean;
  /** The part's own switch. */
  switched_on: boolean;
  /** Its switch and its module's switch are on. */
  enabled: boolean;
  status: string;
  last_ok: boolean | null;
  last_run: string | null;
  items: number;
  can_fetch: boolean;
}

export interface DataModule {
  key: string;
  name: string;
  subtitle: string;
  canton: string | null;
  badge: string | null;
  enabled: boolean;
  parts: DataPart[];
}

export interface DataOverview {
  modules: DataModule[];
  /** Cantons without a module yet. */
  cantons: { code: string; name: string; available: boolean }[];
  access: (DataAccess & { sources: string[] })[];
}

export const dataOverview = () => get<DataOverview>('/api/admin/daten');
export const switchData = (key: string, enabled: boolean) => put<{ key: string; enabled: boolean }>(`/api/admin/daten/${key}`, { enabled });
export const fetchDataNow = (key: string) => post<{ queued: boolean }>(`/api/admin/daten/${key}/abfragen`, {});
// ── Übersicht: "Was liegt auf meinem NAS?" (/admin) ─────────────────────────

export interface OverviewKind {
  key: string;
  label: string;
  /** File endings in this group, for the search link; empty for "Andere". */
  ext: string[];
  files: number;
  bytes: number;
}

export interface NasOverview {
  totals: {
    bytes: number;
    files: number;
    folders: number;
    sources: number;
    indexed: number;
    pending: number;
    share_indexed: number;
    recent_bytes: number;
    recent_files: number;
    recent_kind: string | null;
    recent_days: number;
  };
  kinds: OverviewKind[];
  formats: { ext: string; files: number; bytes: number }[];
  /** Last 15 years, oldest first; the first bar also holds older files (older = true). */
  years: { year: number; files: number; bytes: number; older: boolean }[];
  facts: {
    oldest: { id: string; name: string; modified: string } | null;
    photos: number;
    photos_located: number;
    pages: number;
    ocr_pages: number;
    duplicate_bytes: number;
    unreadable: number;
    unchanged_bytes: number;
    unchanged_files: number;
    unchanged_years: number;
  };
  sources: { id: string; name: string }[];
}

/** One level of the "Grösste Ordner und Dateien" tree. With several sources and none chosen, the folders are the sources. */
export interface TreeLevel {
  source: string | null;
  path: string;
  files: number;
  bytes: number;
  folders: { source: string; path: string; name: string; files: number; bytes: number }[];
  files_list: { id: string; name: string; ext: string; bytes: number; modified: string }[];
  /** Files on this level not in files_list (only the biggest are listed). */
  more_files: number;
  more_bytes: number;
}

export const overviewTree = (source: string | null, path = '') =>
  get<TreeLevel>('/api/admin/overview/tree', { quelle: source ?? undefined, pfad: path || undefined });

export const nasOverview = (source: string | null) => get<NasOverview>('/api/admin/overview', { quelle: source ?? undefined });

// ── Funktionen (System › Funktionen, setup step) ────────────────────────────

export interface FeaturesState extends Features {
  /** Every preset with its switches and labels (not "eigene"). */
  presets: Record<string, Pick<Features, 'content' | 'areas' | 'labels'>>;
  /** After a change: the file endings Dossra reads again. */
  reread?: string[];
}

export interface FeaturesInput {
  preset?: PresetKey;
  content?: Partial<Record<ContentKey, boolean>>;
  areas?: Partial<Record<AreaKey, boolean>>;
}

export const getFeatures = () => get<FeaturesState>('/api/admin/features');
export const saveFeatures = (f: FeaturesInput) => put<FeaturesState>('/api/admin/features', f);

// ── Search exclusions (System › Ausschlüsse) ────────────────────────────────

export type ExclusionKind = 'ordner' | 'name' | 'typ' | 'datei';

export interface ExclusionInput {
  kind: ExclusionKind;
  /** Folder or file path in the source, a name pattern with * and ?, or file endings ("bak tmp"). */
  pattern: string;
  /** One source id, or null for all sources. */
  source: string | null;
  /** Empty: never in search. Otherwise hidden only when the search contains one of these words. */
  words: string[];
  enabled: boolean;
}

export interface Exclusion extends ExclusionInput {
  id: string;
  /** Files the rule covers (all files, whoever may see them). */
  files: number;
  /** A few of them, only ones you may see. */
  examples: string[];
}

export const listExclusions = () => get<{ rules: Exclusion[] }>('/api/admin/exclusions');
export const previewExclusion = (r: ExclusionInput) => post<Exclusion>('/api/admin/exclusions/preview', r);
export const createExclusion = (r: ExclusionInput) => post<Exclusion>('/api/admin/exclusions', r);
export const updateExclusion = (id: string, r: Partial<ExclusionInput>) => patch<Exclusion>(`/api/admin/exclusions/${id}`, r);
export const deleteExclusion = (id: string) => del<void>(`/api/admin/exclusions/${id}`);

// ── KI-Antworten (System › KI-Antworten) ────────────────────────────────────

export type AiProvider = 'infomaniak' | 'proton' | 'openai' | 'anthropic';
export type AiRead = 'files' | 'laws' | 'vkf';

export interface AiState {
  enabled: boolean;
  provider: AiProvider;
  /** Infomaniak: the number of the office's AI product. */
  product_id: string;
  models: Record<AiProvider, string>;
  /** The key itself never comes back from the server. */
  has_key: Record<AiProvider, boolean>;
  needs_product: Record<AiProvider, boolean>;
  /** Models worth trying, best start first. */
  suggested: Record<AiProvider, string[]>;
  reads: Record<AiRead, boolean>;
  /** False when the server may not reach the internet (DOSSRA_OUTBOUND_ENABLED). */
  outbound: boolean;
}

/** Only the given values change. `api_key` and `model` are for the chosen provider. */
export interface AiInput {
  enabled?: boolean;
  provider?: AiProvider;
  product_id?: string;
  model?: string;
  api_key?: string;
  reads?: Partial<Record<AiRead, boolean>>;
}

export const getAi = () => get<AiState>('/api/admin/ai');
export const saveAi = (a: AiInput) => put<AiState>('/api/admin/ai', a);
export const testAi = () => post<{ ok: boolean; detail: string; models: string[] }>('/api/admin/ai/test');
