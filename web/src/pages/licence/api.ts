/**
 * Calls for the licence (/api/licence). Without a valid key indexing pauses; search always works.
 * See docs/licensing.md.
 */
import { get, put } from '../../api';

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
