/**
 * /admin/funktionen/daten: data from federal and canton sources as modules (board "Idee 17").
 *
 * Left: one card per module (Schweiz, Kanton Schwyz) with its parts. Each module and each part has its own switch;
 * a part is used only when its module is on too. Off = not queried, nothing stored (the server deletes the part's
 * entries). Parts marked "eigene Suche" get an "Art" filter value and a result group in search.
 * Right: the other cantons (not built yet), how it works, and the access types with their sources.
 *
 * Every part shows its source and access type; click it to read what the source's terms say and the last query.
 */
import { useState } from 'react';
import { ApiError } from '../../api';
import { formatAgo, formatNumber } from '../../format';
import { dataOverview, fetchDataNow, switchData, type DataModule, type DataOverview, type DataPart } from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';

/** The cantons shown before "Weitere Kantone anzeigen", as on the board. */
const FIRST_CANTONS = 9;

export function DataModulesPage() {
  const { data, error, setData } = useLoad(dataOverview);
  const [failure, setFailure] = useState<string | null>(null);

  async function toggle(key: string, enabled: boolean) {
    setFailure(null);
    try {
      await switchData(key, enabled);
      setData(await dataOverview());
    } catch (e) {
      setFailure(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.');
    }
  }

  return (
    <>
      <AdminTabs crumb="Funktionen › Daten aus Bund und Kantonen" />
      <ErrorBox message={error ?? failure} />
      {!data && !error && <Loading />}
      {data && (
        <div className="dm-page">
          <div className="dm-main">
            {data.modules.map((m) => (
              <ModuleCard key={m.key} module={m} onToggle={toggle} onFetched={async () => setData(await dataOverview())} />
            ))}
          </div>
          <div className="dm-side">
            <OtherCantons cantons={data.cantons} />
            <section className="card dm-note">
              <h2>So wirkt es</h2>
              <div className="dm-note-body">
                <div>
                  Teile mit <b>eigene Suche</b> bekommen in der Suche einen eigenen Filter "Art" und eine Ergebnisgruppe,
                  zum Beispiel "Ausschreibungen".
                </div>
                <div>Kantonale Teile erscheinen nur bei Grundstücken in diesem Kanton.</div>
                <div>Ausgeschaltet = wird nicht abgefragt, nichts gespeichert.</div>
              </div>
            </section>
            <AccessCard access={data.access} />
          </div>
        </div>
      )}
    </>
  );
}

function Switch({ on, label, onChange, disabled = false }: {
  on: boolean;
  label: string;
  onChange: (on: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} className={on ? 'dm-switch on' : 'dm-switch'}
      disabled={disabled} onClick={() => onChange(!on)}>
      <span className="knob" />
    </button>
  );
}

function ModuleCard({ module: m, onToggle, onFetched }: {
  module: DataModule;
  onToggle: (key: string, on: boolean) => void;
  onFetched: () => void;
}) {
  const [open, setOpen] = useState(true);
  return (
    <section className="card dm-module" aria-label={m.name}>
      <div className="dm-module-head">
        <button type="button" className="dm-caret" aria-expanded={open} aria-label={open ? 'Teile ausblenden' : 'Teile zeigen'}
          onClick={() => setOpen(!open)}>
          {open ? '▾' : '▸'}
        </button>
        <Switch on={m.enabled} label={m.name} onChange={(on) => onToggle(m.key, on)} />
        <div className="dm-module-name">
          <b>{m.name}</b> <span>{m.subtitle}</span>
        </div>
        {m.badge && <span className="dm-badge">{m.badge}</span>}
      </div>
      {open && m.parts.map((p) => (
        <PartRow key={p.key} part={p} moduleOn={m.enabled} onToggle={onToggle} onFetched={onFetched} />
      ))}
    </section>
  );
}

function PartRow({ part: p, moduleOn, onToggle, onFetched }: {
  part: DataPart;
  moduleOn: boolean;
  onToggle: (key: string, on: boolean) => void;
  onFetched: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const off = !p.enabled;

  async function fetchNow() {
    try {
      const r = await fetchDataNow(p.key);
      setMessage(r.queued ? 'Abfrage eingeplant. Den Fortschritt siehst du unter Aufgaben.' : 'Eine Abfrage wartet schon.');
      onFetched();
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.');
    }
  }

  return (
    <div className={off ? 'dm-part off' : 'dm-part'}>
      <div className="dm-part-row">
        <Switch on={p.switched_on && moduleOn} label={p.name} disabled={!moduleOn} onChange={(on) => onToggle(p.key, on)} />
        <button type="button" className="dm-part-text" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span className="dm-part-name">
            {p.name}
            {p.own_search && <span className="dm-own">eigene Suche</span>}
          </span>
          <span className="dm-part-desc">
            {p.description}
            {(p.mode === 'feed' || p.mode === 'site') && p.enabled && <> · <StatusText part={p} /></>}
          </span>
        </button>
        <span className="dm-part-source">
          <span>{p.source}</span>
          <span className="dm-access" title={p.terms}>
            <span className="dm-access-icon" aria-hidden>{p.access.icon}</span>
            {p.access.label}
          </span>
        </span>
      </div>
      {open && (
        <div className="dm-part-detail">
          <div><span className="label">Zugang</span> {p.access.label}. {p.terms}{' '}
            <a href={p.terms_url} target="_blank" rel="noreferrer">Bedingungen lesen</a>
          </div>
          <div><span className="label">Stand</span> <StatusText part={p} /></div>
          {p.can_fetch && p.enabled && (
            <div className="admin-actions">
              <button type="button" className="plain-button" onClick={fetchNow}>Jetzt abfragen</button>
              {message && <span className="tasks-message">{message}</span>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** "214 gespeichert, Stand vor 3 Std." or the error of the last query. Site parts also say how many projects were
 * checked ("12 Projekte geprüft, 3 Treffer, …"). */
function StatusText({ part: p }: { part: DataPart }) {
  if (p.mode !== 'feed' && p.mode !== 'site') return <>{p.status}</>;
  if (!p.last_run) return <>{p.status}</>;
  if (p.last_ok === false) return <span className="dm-status-fail">{p.status} ({formatAgo(p.last_run)})</span>;
  if (p.mode === 'site') return <>{p.status}, Stand {formatAgo(p.last_run)}</>;
  return <>{formatNumber(p.items)} gespeichert, Stand {formatAgo(p.last_run)}</>;
}

function OtherCantons({ cantons }: { cantons: DataOverview['cantons'] }) {
  const [all, setAll] = useState(false);
  const shown = all ? cantons : cantons.slice(0, FIRST_CANTONS);
  return (
    <section className="card dm-cantons" aria-label="Weitere Kantone">
      <h2>Weitere Kantone</h2>
      {shown.map((c) => (
        <div key={c.code} className="dm-canton off">
          <span className="dm-caret" aria-hidden>▸</span>
          <Switch on={false} label={c.name} disabled onChange={() => undefined} />
          <b>{c.name} <span className="mono">{c.code}</span></b>
          <span className="dm-canton-state">folgt</span>
        </div>
      ))}
      {cantons.length > FIRST_CANTONS && (
        <button type="button" className="dm-more" onClick={() => setAll(!all)}>
          {all ? 'Weniger anzeigen' : `+ Weitere Kantone anzeigen (${cantons.length - FIRST_CANTONS})`}
        </button>
      )}
    </section>
  );
}

/** "swisstopo, BFS, MeteoSwiss" or "swisstopo, BFS +3" (the full list is the tooltip). */
export function shortList(names: string[], max = 2): string {
  return names.length <= max + 1 ? names.join(', ') : `${names.slice(0, max).join(', ')} +${names.length - max}`;
}

function AccessCard({ access }: { access: DataOverview['access'] }) {
  return (
    <section className="card dm-note" aria-label="Zugang je Quelle">
      <h2>Zugang je Quelle</h2>
      {access.map((a) => (
        <div key={a.key} className="dm-access-row">
          <span className="dm-access-box" aria-hidden>{a.icon}</span>
          <span className="dm-access-label">{a.label}</span>
          <span className="dm-access-sources" title={a.sources.join(', ')}>{shortList(a.sources)}</span>
        </div>
      ))}
      <div className="dm-foot">
        Wird pro Quelle geprüft, bevor wir sie einbauen. Klick auf einen Teil zeigt die Bedingungen und den Stand der
        letzten Abfrage.
      </div>
    </section>
  );
}
