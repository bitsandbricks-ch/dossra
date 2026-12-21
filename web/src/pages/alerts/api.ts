/** Calls for change alerts (/api/alerts*) and watched public pages (/api/watches*). */
import { del, get, patch, post } from '../../api';

export interface Alert {
  id: string;
  /** "norm_replaced" (an edition a project works to is replaced) or "watch_changed" (a watched page changed). */
  kind: string;
  title: string;
  body: string | null;
  created: string;
  resolved: string | null;
  norm_id: string | null;
  project_id: string | null;
  watch_id: string | null;
}

export const ALERT_KINDS: Record<string, string> = {
  norm_replaced: 'Norm ersetzt',
  watch_changed: 'Seite geändert',
};

export const kindLabel = (kind: string) => ALERT_KINDS[kind] ?? kind;

export interface AlertFilter {
  /** Only alerts nobody has marked done yet (the default). */
  openOnly?: boolean;
  kind?: string | null;
  normId?: string | null;
}

export const listAlerts = (f: AlertFilter = {}) =>
  get<Alert[]>('/api/alerts', { open_only: f.openOnly ?? true, kind: f.kind, norm_id: f.normId });
export const resolveAlert = (id: string) => post<{ ok: boolean }>(`/api/alerts/${encodeURIComponent(id)}/resolve`);

export interface Watch {
  id: string;
  name: string;
  url: string;
  norm_id: string | null;
  enabled: boolean;
  last_checked: string | null;
  last_changed: string | null;
  /** "ok (200)", "ok, Fassung gültig ab 01.07.2026" or "Fehler: ConnectError". */
  status: string | null;
  /** Where the change is found: "fedlex", "eurlex", "rss" (a news feed) or "seite" (the page text). */
  source: string;
  /** Added by Dossra for a Grundlagen entry (weekly check). Pause it to stop it; deleting brings it back. */
  auto: boolean;
  /** Newest version seen: a date (Fedlex, feeds) or a consolidated CELEX number (EUR-Lex). */
  version: string | null;
}

export const WATCH_SOURCES: Record<string, string> = {
  fedlex: 'Fedlex',
  eurlex: 'EUR-Lex',
  rss: 'Newsfeed',
  seite: 'Seite',
};

/** "gültig ab 01.07.2026", "konsolidiert 29.05.2026", "letzter Eintrag 24.11.2026", or null. */
export function versionText(w: Pick<Watch, 'source' | 'version'>): string | null {
  const v = w.version;
  if (!v) return null;
  const m = /(\d{4})-?(\d{2})-?(\d{2})$/.exec(v);
  const day = m ? `${m[3]}.${m[2]}.${m[1]}` : v;
  if (w.source === 'fedlex') return `gültig ab ${day}`;
  if (w.source === 'eurlex') return `konsolidiert ${day}`;
  if (w.source === 'rss') return `letzter Eintrag ${day}`;
  return null;
}

export interface WatchInput {
  name?: string;
  url?: string;
  norm_id?: string | null;
  enabled?: boolean;
}

export const listWatches = () => get<Watch[]>('/api/watches');
export const addWatch = (body: { name: string; url: string; norm_id?: string | null }) => post<{ id: string }>('/api/watches', body);
export const updateWatch = (id: string, body: WatchInput) => patch<{ ok: boolean }>(`/api/watches/${encodeURIComponent(id)}`, body);
export const deleteWatch = (id: string) => del<void>(`/api/watches/${encodeURIComponent(id)}`);
/** Queue a check of all watched pages now, instead of waiting for the weekly run. */
export const checkWatchesNow = () => post<{ queued: boolean }>('/api/watches/check');
