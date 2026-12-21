/** Small pieces every System page uses: the tab row, loading data, the error box, the test result line. */
import { Loader } from '@mantine/core';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { useFeatures, type AreaKey } from '../../features';
import { formatNumber } from '../../format';
import type { CheckResult } from './api';
import type { Tone } from './tasks';

const TABS: { to: string; label: string; end?: boolean; area?: AreaKey }[] = [
  { to: '/admin', label: 'Übersicht', end: true },
  { to: '/admin/quellen', label: 'Datenquellen' },
  { to: '/admin/lizenz', label: 'Module und Lizenz' },
  // No `end`: /admin/funktionen/daten (data from federal and cantonal offices) keeps this tab highlighted.
  { to: '/admin/funktionen', label: 'Funktionen' },
  { to: '/admin/ausschluesse', label: 'Ausschlüsse' },
  { to: '/admin/ki', label: 'KI-Antworten', area: 'questions' },
  { to: '/admin/doppelte', label: 'Doppelte Dateien', area: 'duplicates' },
  { to: '/admin/personen', label: 'Personen und Rechte' },
  { to: '/admin/aufgaben', label: 'Aufgaben' },
];

/**
 * Title row of every System page (boards "Idee 4" and "Idee 11"): "System" on the left, the tabs on the right.
 * A page can set its own title and put controls before the tabs (Übersicht, board "Idee 13").
 * `crumb` names a sub-page next to the title (board "Idee 17": "Funktionen › Daten aus Bund und Kantonen").
 */
export function AdminTabs({ title = 'System', crumb, children }: { title?: string; crumb?: string; children?: ReactNode }) {
  const features = useFeatures();
  return (
    <div className={crumb ? 'admin-title with-crumb' : 'admin-title'}>
      <h1>{title}</h1>
      {crumb && <span className="admin-crumb">{crumb}</span>}
      {children}
      <nav className="admin-tabs" aria-label="System">
        {TABS.filter((t) => !t.area || features.areas[t.area]).map((t) => (
          <NavLink key={t.to} to={t.to} end={t.end} className={({ isActive }) => (isActive ? 'active' : '')}>
            {t.label}
          </NavLink>
        ))}
      </nav>
    </div>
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

/** German names for stored job states (the Übersicht counts). */
export const JOB_STATUS: Record<string, string> = {
  queued: 'Wartet',
  running: 'Läuft',
  succeeded: 'Fertig',
  dead: 'Fehlgeschlagen',
  cancelled: 'Abgebrochen',
  merged: 'Zusammengelegt',
};

/** A row of segments like the mock's "Jetzt · Verlauf · Zeitplan" (real buttons, one pressed). */
export function Segments({ items, value, onChange, label }: {
  items: { value: string; label: string }[]; value: string; onChange: (v: string) => void; label: string;
}) {
  return (
    <div className="segments" role="group" aria-label={label}>
      {items.map((i) => (
        <button key={i.value} type="button" aria-pressed={i.value === value} onClick={() => onChange(i.value)}>{i.label}</button>
      ))}
    </div>
  );
}

export function StateChip({ label, tone, count }: { label: string; tone: Tone; count?: number }) {
  return (
    <span className={`state-chip tone-${tone}`}>
      <span className="dot" aria-hidden="true" />
      {label}{count !== undefined ? ` ${formatNumber(count)}` : ''}
    </span>
  );
}
