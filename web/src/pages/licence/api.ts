/**
 * Calls for the licence (/api/licence). Without a valid key indexing pauses; search always works.
 * See docs/licensing.md.
 */
import { get, put } from '../../api';
import type { DataPart } from '../admin/api';

/** missing, lab, development, valid, expiring, grace, expired, not_yet_valid, invalid */
export type LicenceState = string;

export interface LicenceInfo {
  state: LicenceState;
  /** Whether new and changed files are read from the sources. */
  indexing: boolean;
  days_left: number | null;
  /** A test installation (DOSSRA_ENV=lab): show the banner on every page. */
  lab: boolean;
  /** German texts for the banner. */
  warnings: string[];
  /** Admins only from here on. */
  limits?: { users: number | null; sources: number | null };
  usage?: { users: number; sources: number };
  dev_key?: boolean;
  licence?: {
    licence_id: string;
    licensee: { name: string; reference: string | null; contact: string | null };
    issued_at: string;
    not_before: string;
    expires_at: string;
    grace_days: number;
    grace_ends_at: string;
    evaluation: boolean;
  } | null;
}

export const getLicence = () => get<LicenceInfo>('/api/licence');
export const installLicence = (text: string) => put<LicenceInfo>('/api/admin/licence', { text });

export const STATE_LABELS: Record<string, string> = {
  missing: 'Kein Lizenzschlüssel',
  lab: 'Testinstallation',
  development: 'Entwicklung',
  valid: 'Gültig',
  expiring: 'Läuft bald ab',
  grace: 'Abgelaufen, Übergangsfrist',
  expired: 'Abgelaufen',
  not_yet_valid: 'Noch nicht gültig',
  invalid: 'Ungültig',
};

/** "2027-03-01T12:00:00+00:00" -> "01.03.2027" */
export function day(iso: string): string {
  return new Date(iso).toLocaleDateString('de-CH', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

/** One content pack on a module card (Normenregister-Abo, Kantone, ...). */
export interface AddOnInfo {
  id: string;
  /** With the licensed scope, e.g. "Kantone SZ, ZG, LU, ZH". */
  label: string;
  /** Right-hand text: "inbegriffen", "pro Kanton", "Zusatz", ... */
  note: string;
  licensed: boolean;
  until: string | null;
  scope: string[];
}

/** active, trial, grace, expired, not_licensed (docs/licensing.md, "Modules"). */
export type ModuleState = 'active' | 'trial' | 'grace' | 'expired' | 'not_licensed';

export interface ModuleInfo {
  id: string;
  name: string;
  tagline: string;
  includes: string[];
  state: ModuleState;
  /** German chip text: "Aktiv", "Test, noch 21 Tage", "Nicht lizenziert", ... */
  label: string;
  /** Whether new work may start in the module. Reading and search always work. */
  writable: boolean;
  readable: boolean;
  /** Last day of use (YYYY-MM-DD). */
  until: string | null;
  days_left: number | null;
  add_ons: AddOnInfo[];
}

export interface ModulesInfo {
  basis: { id: string; name: string; tagline: string; includes: string[] };
  modules: ModuleInfo[];
}

/** A switch of System › Funktionen that the module uses. */
export interface ModuleSwitch {
  store: 'content' | 'areas';
  key: string;
  label: string;
  help: string;
  on: boolean;
}

export interface CantonSwitch {
  code: string;
  name: string;
  /** Key for switchData(), e.g. "sz". */
  key: string;
  licensed: boolean;
  /** The office's own switch. Counts only when the canton is licensed. */
  on: boolean;
}

export interface ModuleSettings {
  module: ModuleInfo;
  switches: ModuleSwitch[];
  /** null: the module uses no parcel data. */
  cantons: CantonSwitch[] | null;
  data: { key: string; enabled: boolean; parts: DataPart[] } | null;
}

export const getModuleSettings = (id: string) => get<ModuleSettings>(`/api/admin/modules/${encodeURIComponent(id)}`);
export const getModules = () => get<ModulesInfo>('/api/modules');

/** "2027-12-31" or an ISO time -> "31.12.2027" (calendar days, no time zone shift). */
export function calendarDay(value: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return m ? `${m[3]}.${m[2]}.${m[1]}` : day(value);
}
