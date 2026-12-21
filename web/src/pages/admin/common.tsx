/** Small pieces every System page uses: the tab row, loading data, the error box, the test result line. */
import { Loader } from '@mantine/core';
import { useCallback, useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import type { CheckResult } from './api';

const TABS = [
  { to: '/admin', label: 'Übersicht', end: true },
  { to: '/admin/quellen', label: 'Quellen' },
  { to: '/admin/personen', label: 'Personen' },
  { to: '/admin/auftraege', label: 'Aufträge' },
  { to: '/admin/zeitplaene', label: 'Zeitpläne' },
  { to: '/admin/lizenz', label: 'Lizenz' },
];

export function AdminTabs() {
  return (
    <nav className="admin-tabs" aria-label="System">
      {TABS.map((t) => (
        <NavLink key={t.to} to={t.to} end={t.end} className={({ isActive }) => (isActive ? 'active' : '')}>
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}

/** Loads data once and on `reload()`. `error` holds the server's German text. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(load, deps);
  const reload = useCallback(() => {
    run().then(
      (d) => (setData(d), setError(null)),
      (e: Error) => setError(e.message),
    );
  }, [run]);
  useEffect(reload, [reload]);
  return { data, error, reload, setData };
}

export function ErrorBox({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="notice error" role="alert">
      <span className="label">Fehler</span>
      <div>{message}</div>
    </div>
  );
}

export function Loading() {
  return <Loader color="dark" size="sm" aria-label="Lädt" />;
}

export function CheckLine({ result }: { result: CheckResult | null }) {
  if (!result) return null;
  return (
    <div className={`admin-check ${result.ok ? 'ok' : 'fail'}`} role="status">
      {result.ok ? 'Verbindung ok' : 'Verbindung fehlgeschlagen'}
      {result.detail ? `: ${result.detail}` : ''}
    </div>
  );
}

/** German names for job states. */
export const JOB_STATUS: Record<string, string> = {
  queued: 'Wartet',
  running: 'Läuft',
  succeeded: 'Fertig',
  dead: 'Fehlgeschlagen',
  cancelled: 'Abgebrochen',
};

/** German names for job kinds; unknown kinds are shown as they are. */
export const JOB_KIND: Record<string, string> = {
  'sources.sync': 'Quelle lesen',
  'sources.sync_all': 'Alle Quellen abgleichen',
  'index.process_pending': 'Neue Dateien indexieren',
  'index.refresh_meta': 'Rechte und Projekte nachführen',
  'index.rebuild': 'Index neu aufbauen',
  'norms.reindex': 'Normenregister indexieren',
  'norms.check_watches': 'Normen- und Gesetzesseiten prüfen',
  'norms.check_replacements': 'Ersetzte Normen melden',
  'housekeeping.prune': 'Aufräumen',
};
