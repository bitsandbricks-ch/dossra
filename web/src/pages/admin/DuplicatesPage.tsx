/**
 * /admin/doppelte: files with identical content (board "Idee 11"). The server groups files by their SHA-256 hash,
 * whatever they are called and wherever they are; the oldest file is the original, the others are copies.
 *
 * Dossra never deletes anything: this page only shows the copies and how much space they take twice. The office
 * decides on the NAS. A person sees only the files their NAS groups allow (copies they can't see are not counted).
 *
 * Filters live in the URL: quelle, groesse (MB), typ (comma list), projekt, sort, anzahl (groups loaded).
 */
import { Menu } from '@mantine/core';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { formatBytes, formatDate, formatNumber } from '../../format';
import { duplicatesCsvUrl, hashMissing, listDuplicates, type DuplicateFilters, type DuplicateGroup, type DuplicateList } from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';

const PAGE = 50;

export const SIZES = [
  { mb: 1, label: 'Grösser als 1 MB' },
  { mb: 10, label: 'Grösser als 10 MB' },
  { mb: 100, label: 'Grösser als 100 MB' },
  { mb: 1024, label: 'Grösser als 1 GB' },
];

const SORTS = [
  { value: 'platz', label: 'Platz' },
  { value: 'anzahl', label: 'Anzahl Kopien' },
  { value: 'name', label: 'Name' },
] as const;

/** "11 %", "0,4 %", "< 0,1 %". */
export function formatShare(share: number): string {
  const pct = share * 100;
  if (pct === 0) return '0 %';
  if (pct < 0.1) return '< 0,1 %';
  return `${pct < 10 ? pct.toFixed(1).replace('.', ',') : Math.round(pct)} %`;
}

export function DuplicatesPage() {
  const [params, setParams] = useSearchParams();
  const filters: DuplicateFilters = {
    source: params.get('quelle'),
    min_mb: params.get('groesse') ? Number(params.get('groesse')) : null,
    typ: params.get('typ')?.split(',').filter(Boolean) ?? [],
    projekt: params.get('projekt'),
    sort: (params.get('sort') as DuplicateFilters['sort']) ?? 'platz',
  };
  const count = Number(params.get('anzahl')) || PAGE;
  const key = params.toString();
  const list = useLoad(() => listDuplicates(filters, count), [key]);

  function set(next: Record<string, string | null>) {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    if (!('anzahl' in next)) p.delete('anzahl');
    setParams(p, { replace: true });
  }

  const d = list.data;
  return (
    <>
      <AdminTabs />
      <ErrorBox message={list.error} />
      {!d && !list.error && <Loading />}
      {d && (
        <>
          <Totals data={d} />
          <div className="dup-filters">
            <Pill name="Quelle" all="Alle Quellen" value={filters.source ?? null} onChange={(v) => set({ quelle: v })}
              items={d.options.sources.map((x) => ({ value: x.id, label: x.name }))} />
            <Pill name="Grösse" all="Alle Grössen" value={filters.min_mb ? String(filters.min_mb) : null} showChoice
              onChange={(v) => set({ groesse: v })} items={SIZES.map((x) => ({ value: String(x.mb), label: x.label }))} />
            <Pill name="Dateityp" all="Alle Dateitypen" value={filters.typ?.[0] ?? null} onChange={(v) => set({ typ: v })}
              items={d.options.types.map((x) => ({ value: x, label: x.toUpperCase() }))} />
            <Pill name="Projekt" all="Alle Projekte" value={filters.projekt ?? null} onChange={(v) => set({ projekt: v })}
              items={d.options.projects.map((x) => ({ value: x.id, label: `${x.number} ${x.name}` }))} />
            <Menu position="bottom-start" radius="md" shadow="md">
              <Menu.Target>
                <button type="button" className="filter-pill on">Vergleich: Hash (identisch)<span className="caret" aria-hidden>▾</span></button>
              </Menu.Target>
              <Menu.Dropdown miw={240}>
                <Menu.Item rightSection="✓">Hash (identisch)</Menu.Item>
                <Menu.Label>Gleicher Inhalt Byte für Byte, egal wie die Datei heisst</Menu.Label>
              </Menu.Dropdown>
            </Menu>
            <span style={{ flex: 1 }} />
            <a className="open-button" href={duplicatesCsvUrl(filters)} download>Liste als Excel</a>
          </div>
          <MissingHashes data={d} onStarted={list.reload} />
          <section className="card dup-list">
            <div className="admin-panel-head">
              <span className="dup-head">
                <b>{formatNumber(d.totals.groups)} {d.totals.groups === 1 ? 'Gruppe' : 'Gruppen'}</b>
                <span className="dup-muted">gleicher Inhalt per SHA-256-Hash, egal wie die Datei heisst</span>
              </span>
              <Menu position="bottom-end" radius="md" shadow="sm">
                <Menu.Target>
                  <button type="button" className="dup-sort">
                    Sortieren: <b>{SORTS.find((x) => x.value === filters.sort)?.label} ▾</b>
                  </button>
                </Menu.Target>
                <Menu.Dropdown>
                  {SORTS.map((x) => (
                    <Menu.Item key={x.value} onClick={() => set({ sort: x.value === 'platz' ? null : x.value })}
                      rightSection={x.value === filters.sort ? '✓' : null}>{x.label}</Menu.Item>
                  ))}
                </Menu.Dropdown>
              </Menu>
            </div>
            {d.groups.length === 0 ? (
              <div className="dup-empty">
                {d.totals.groups === 0 && !hasFilter(filters)
                  ? 'Keine doppelten Dateien gefunden.'
                  : 'Keine doppelten Dateien für diese Filter.'}
              </div>
            ) : (
              <ul className="dup-groups">
                {d.groups.map((g, i) => <GroupRow key={g.sha256} group={g} startOpen={i === 0} />)}
              </ul>
            )}
            {d.groups.length < d.totals.groups && (
              <div className="dup-more">
                <button type="button" className="open-button" onClick={() => set({ anzahl: String(count + PAGE) })}>
                  Weitere {formatNumber(Math.min(PAGE, d.totals.groups - d.groups.length))} laden
                </button>
              </div>
            )}
            <div className="dup-note">Dossra löscht nichts. Du entscheidest auf dem NAS.</div>
          </section>
        </>
      )}
    </>
  );
}

function hasFilter(f: DuplicateFilters) {
  return !!(f.source || f.min_mb || f.typ?.length || f.projekt);
}

function Totals({ data }: { data: DuplicateList }) {
  const t = data.totals;
  return (
    <div className="schild">
      <div className="schild-grid admin-stats dup-stats">
        <div><div className="value mono">{formatNumber(t.groups)}</div><div className="label">Gruppen mit Kopien</div></div>
        <div><div className="value mono amber">{formatNumber(t.extra_files)}</div><div className="label">überzählige Dateien</div></div>
        <div><div className="value mono amber">{formatBytes(t.wasted)}</div><div className="label">belegt doppelt</div></div>
        <div><div className="value mono">{formatShare(t.share)}</div><div className="label">des Archivs</div></div>
      </div>
    </div>
  );
}

function MissingHashes({ data, onStarted }: { data: DuplicateList; onStarted: () => void }) {
  const [busy, setBusy] = useState(false);
  if (data.missing_hash === 0) return null;
  return (
    <div className="dup-missing" role="status">
      <span>
        {formatNumber(data.missing_hash)} {data.missing_hash === 1 ? 'Datei hat' : 'Dateien haben'} noch keine Prüfsumme
        und {data.missing_hash === 1 ? 'fehlt' : 'fehlen'} hier.{' '}
        {data.hashing
          ? <>Dossra rechnet sie gerade nach (<Link to="/admin/aufgaben">Aufgaben</Link>).</>
          : 'Dossra rechnet sie nach dem nächsten Indexieren nach.'}
      </span>
      {!data.hashing && (
        <button type="button" className="open-button" disabled={busy}
          onClick={async () => { setBusy(true); await hashMissing(); setBusy(false); onStarted(); }}>
          Jetzt nachrechnen
        </button>
      )}
    </div>
  );
}

function GroupRow({ group: g, startOpen }: { group: DuplicateGroup; startOpen: boolean }) {
  const [open, setOpen] = useState(startOpen);
  // The source is named only when the copies are on more than one source; the path says the rest.
  const manySources = new Set(g.files.map((f) => f.source)).size > 1;
  return (
    <li className="dup-group">
      <button type="button" className="dup-row" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="dup-caret" aria-hidden>{open ? '▾' : '▸'}</span>
        <span className="dup-ext mono">{(g.ext || '–').toUpperCase()}</span>
        <span className="dup-name">{g.name}</span>
        <span className="dup-count">{g.count} Kopien</span>
        <span className="dup-size mono">{formatBytes(g.size)}</span>
        <span className="dup-wasted mono" title="belegt doppelt">{formatBytes(g.wasted)}</span>
      </button>
      {open && (
        <ul className="dup-files">
          {g.files.map((f) => (
            <li key={f.id} className={f.original ? 'original' : ''}>
              <Link className="dup-path mono" to={`/dateien/${f.id}`} title={`${f.source}: ${f.path}`}>{f.path}</Link>
              {manySources && <span className="dup-source">{f.source}</span>}
              <span className="dup-date mono">{formatDate(f.modified)}</span>
              {f.original ? <span className="dup-original">Original (ältestes)</span> : <span className="dup-original-slot" />}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** A filter pill with a menu: neutral when "all", green with the choice when one is set. */
function Pill({ name, all, value, items, onChange, showChoice = false }: {
  name: string;
  all: string;
  value: string | null;
  items: { value: string; label: string }[];
  onChange: (v: string | null) => void;
  /** Show the choice alone ("Grösser als 10 MB") instead of "Name: choice". */
  showChoice?: boolean;
}) {
  const chosen = items.find((x) => x.value === value)?.label ?? value;
  const menu = (
    <Menu position="bottom-start" radius="md" shadow="md">
      <Menu.Target>
        <button type="button" className={value ? 'filter-pill on' : 'filter-pill'} aria-label={value ? `${name}: ${chosen}` : name}>
          {value ? (showChoice ? chosen : <>{name}: <b>{chosen}</b></>) : (name === 'Quelle' ? all : name)}
          {!value && <span className="caret" aria-hidden>▾</span>}
        </button>
      </Menu.Target>
      <Menu.Dropdown miw={200}>
        <Menu.Item onClick={() => onChange(null)} rightSection={!value ? '✓' : null}>{all}</Menu.Item>
        {items.length > 0 && <Menu.Divider />}
        <div style={{ maxHeight: 300, overflowY: 'auto' }}>
          {items.map((x) => (
            <Menu.Item key={x.value} onClick={() => onChange(x.value)} rightSection={x.value === value ? '✓' : null}>{x.label}</Menu.Item>
          ))}
        </div>
      </Menu.Dropdown>
    </Menu>
  );
  if (!value) return menu;
  // Set: the pill turns green and gets a × that clears it (board "Idee 11": "Grösser als 10 MB ×").
  return (
    <span className="dup-pill-set">
      {menu}
      <button type="button" className="dup-clear" aria-label={`${name} zurücksetzen`} onClick={() => onChange(null)}>×</button>
    </span>
  );
}
