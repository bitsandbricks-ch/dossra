/**
 * /admin (System › Übersicht): "Was liegt auf meinem NAS?" (board "Idee 13"). Totals, space by type (or file
 * count), top formats, data per year, the biggest folders and a few facts, all from the index; Dossra doesn't ask
 * the NAS. Only files the viewer's NAS groups allow are counted. The source menu lives in the address (?quelle=).
 *
 * A click on a type, format or year opens the search for exactly those files (typ:, jahr:).
 */
import { Menu, Modal } from '@mantine/core';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { formatNumber } from '../../format';
import { nasOverview, rebuildIndex, systemStatus, type NasOverview, type OverviewKind } from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';

const TB = 1024 ** 4;
const GB = 1024 ** 3;
const MB = 1024 ** 2;

/** Sizes as on the board: "3,44 TB", "412 GB", "18 MB". */
export function formatSize(bytes: number): string {
  if (bytes >= TB) return `${(bytes / TB).toFixed(2).replace('.', ',')} TB`;
  if (bytes >= GB) return `${formatNumber(Math.round(bytes / GB))} GB`;
  if (bytes >= MB) return `${formatNumber(Math.round(bytes / MB))} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

/** "96 %", "99,6 %" just below 100, never "100 %" while files are missing. */
export function formatPercent(share: number): string {
  const pct = share * 100;
  if (pct >= 99.95 && share < 1) return '99,9 %';
  if (pct > 99 && pct < 100) return `${pct.toFixed(1).replace('.', ',')} %`;
  return `${Math.round(pct)} %`;
}

/** The search for files with these endings: "typ:pdf" or "typ:(jpg ODER png)". */
export function typeQuery(ext: string[]): string {
  return ext.length === 1 ? `typ:${ext[0]}` : `typ:(${ext.join(' ODER ')})`;
}

const searchLink = (q: string) => `/?q=${encodeURIComponent(q)}`;

export function AdminHome() {
  const [params, setParams] = useSearchParams();
  const source = params.get('quelle');
  const data = useLoad(() => nasOverview(source), [source]);
  const d = data.data;

  function setSource(id: string | null) {
    const p = new URLSearchParams(params);
    if (id) p.set('quelle', id);
    else p.delete('quelle');
    setParams(p, { replace: true });
  }

  return (
    <>
      <AdminTabs title="Was liegt auf meinem NAS?">
        <SourceMenu data={d} value={source} onChange={setSource} />
      </AdminTabs>
      <ErrorBox message={data.error} />
      {!d && !data.error && <Loading />}
      {d && (
        <div className="ov-page">
          <Totals data={d} />
          <div className="ov-grid">
            <div className="ov-col ov-wide">
              <Kinds kinds={d.kinds} />
              <Years years={d.years} />
            </div>
            <div className="ov-col">
              <Formats data={d} />
            </div>
            <div className="ov-col">
              <Folders data={d} />
              <Facts data={d} />
            </div>
          </div>
          <Rebuild />
        </div>
      )}
    </>
  );
}

function SourceMenu({ data, value, onChange }: { data: NasOverview | null; value: string | null; onChange: (v: string | null) => void }) {
  const sources = data?.sources ?? [];
  const chosen = sources.find((s) => s.id === value)?.name;
  return (
    <Menu position="bottom-end" radius="md" shadow="md">
      <Menu.Target>
        <button type="button" className={value ? 'filter-pill on' : 'filter-pill'}>
          {chosen ?? 'Alle Datenquellen'} <span className="caret" aria-hidden>▾</span>
        </button>
      </Menu.Target>
      <Menu.Dropdown miw={220}>
        <Menu.Item onClick={() => onChange(null)} rightSection={!value ? '✓' : null}>Alle Datenquellen</Menu.Item>
        {sources.length > 0 && <Menu.Divider />}
        {sources.map((s) => (
          <Menu.Item key={s.id} onClick={() => onChange(s.id)} rightSection={s.id === value ? '✓' : null}>{s.name}</Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}

function Totals({ data }: { data: NasOverview }) {
  const t = data.totals;
  return (
    <section className="ov-card ov-totals" aria-label="Gesamt">
      <div>
        <div className="ov-big">{formatSize(t.bytes)}</div>
        <div className="ov-sub">auf {t.sources} {t.sources === 1 ? 'Datenquelle' : 'Datenquellen'}</div>
        <div className="ov-note">Ø {formatSize(t.files ? t.bytes / t.files : 0)} pro Datei</div>
      </div>
      <div>
        <div className="ov-big">{formatNumber(t.files)}</div>
        <div className="ov-sub">Dateien</div>
        <div className="ov-note">in {formatNumber(t.folders)} {t.folders === 1 ? 'Ordner' : 'Ordnern'}</div>
      </div>
      <div>
        <div className="ov-big">{formatPercent(t.share_indexed)}</div>
        <div className="ov-sub">im Index</div>
        <div className="ov-note">{t.pending ? `${formatNumber(t.pending)} warten aufs Lesen` : 'alles gelesen'}</div>
      </div>
      <div>
        <div className="ov-big">+{formatSize(t.recent_bytes)}</div>
        <div className="ov-sub">letzte {t.recent_days} Tage</div>
        <div className="ov-note">{t.recent_kind ? `vor allem ${t.recent_kind}` : 'nichts Neues'}</div>
      </div>
    </section>
  );
}

function Kinds({ kinds }: { kinds: OverviewKind[] }) {
  const [by, setBy] = useState<'bytes' | 'files'>('bytes');
  // Largest first, "Andere" always last (as on the board).
  const rows = [...kinds.filter((k) => k.key !== 'andere').sort((a, b) => b[by] - a[by]), ...kinds.filter((k) => k.key === 'andere')]
    .filter((k) => k.files > 0);
  const max = Math.max(1, ...rows.map((k) => k[by]));
  return (
    <section className="ov-card ov-pad">
      <div className="ov-head">
        <b>Platz nach Art</b>
        <span className="ov-flex" />
        <span className="segments" role="group" aria-label="Messen nach">
          <button type="button" aria-pressed={by === 'bytes'} onClick={() => setBy('bytes')}>Platz</button>
          <button type="button" aria-pressed={by === 'files'} onClick={() => setBy('files')}>Anzahl</button>
        </span>
      </div>
      {rows.length === 0 && <div className="ov-empty">Noch keine Dateien im Index.</div>}
      {rows.map((k) => {
        const title = `${k.label}: ${formatSize(k.bytes)}, ${formatNumber(k.files)} Dateien`;
        const bar = (
          <>
            <span>{k.label}</span>
            <span className="ov-track"><span className="ov-bar" style={{ width: `${(k[by] / max) * 100}%` }} /></span>
            <span className="ov-val">
              {by === 'bytes'
                ? <>{formatSize(k.bytes)} <span>{formatNumber(k.files)} Dat.</span></>
                : <>{formatNumber(k.files)} Dat. <span>{formatSize(k.bytes)}</span></>}
            </span>
          </>
        );
        return k.ext.length ? (
          <Link key={k.key} className="ov-kind" to={searchLink(typeQuery(k.ext))} title={title}>{bar}</Link>
        ) : (
          <div key={k.key} className="ov-kind" title={title}>{bar}</div>
        );
      })}
      <div className="ov-hint">Hover zeigt Werte, Klick sucht genau diese Dateien.</div>
    </section>
  );
}

function Years({ years }: { years: NasOverview['years'] }) {
  const max = Math.max(1, ...years.map((y) => y.bytes));
  const peak = years.reduce((a, b) => (b.bytes > a.bytes ? b : a), years[0]);
  return (
    <section className="ov-card ov-pad">
      <div className="ov-head ov-baseline">
        <b>Neu pro Jahr</b>
        <span className="ov-muted">nach Änderungsdatum</span>
        <span className="ov-flex" />
        {peak && peak.bytes > 0 && (
          <span className="ov-peak">{peak.year}: <b>{formatSize(peak.bytes)}</b> (Spitze)</span>
        )}
      </div>
      <div className="ov-years">
        {years.map((y) => (
          <Link key={y.year} className="ov-year" to={searchLink(y.older ? `jahr:1900-${y.year}` : `jahr:${y.year}`)}
            title={`${y.older ? `bis ${y.year}` : y.year}: ${formatSize(y.bytes)}, ${formatNumber(y.files)} Dateien`}>
            <span className="ov-col-track"><span className="ov-col-bar" style={{ height: `${(y.bytes / max) * 100}%` }} /></span>
            <span className="ov-year-label">{y.older ? '≤' : ''}'{String(y.year).slice(2)}</span>
          </Link>
        ))}
      </div>
    </section>
  );
}

function Formats({ data }: { data: NasOverview }) {
  return (
    <section className="ov-card ov-pad">
      <b className="ov-title">Top-Formate</b>
      <table className="ov-formats">
        <thead>
          <tr><th>Format</th><th>Platz</th><th>Dateien</th></tr>
        </thead>
        <tbody>
          {data.formats.map((f) => (
            <tr key={f.ext}>
              <td><Link to={searchLink(typeQuery([f.ext]))} className="ext" title={`Alle ${f.ext.toUpperCase()}-Dateien suchen`}>{f.ext.toUpperCase()}</Link></td>
              <td>{formatSize(f.bytes)}</td>
              <td>{formatNumber(f.files)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {data.formats.length === 0 && <div className="ov-empty">Noch keine Dateien im Index.</div>}
    </section>
  );
}

function Row({ icon, label, value, to }: { icon: string; label: string; value: string; to?: string }) {
  return (
    <div className="ov-row ov-fact">
      <span className="ov-icon" aria-hidden>{icon}</span>
      <span className="ov-row-label">{to ? <Link to={to}>{label}</Link> : label}</span>
      <span className="ov-row-value">{value}</span>
    </div>
  );
}

function Folders({ data }: { data: NasOverview }) {
  return (
    <section className="ov-card ov-list">
      <b className="ov-title">Grösste Ordner</b>
      {data.folders.map((f) => (
        <div key={`${f.source}/${f.path}`} className="ov-row" title={`${formatNumber(f.files)} Dateien`}>
          <span className="ov-icon" aria-hidden>▤</span>
          <span className="ov-row-label">{f.path || '(oberste Ebene)'}{f.source && <span className="ov-muted"> · {f.source}</span>}</span>
          <span className="ov-row-value mono">{formatSize(f.bytes)}</span>
        </div>
      ))}
      {data.folders.length === 0 && <div className="ov-empty">Noch keine Dateien im Index.</div>}
    </section>
  );
}

function Facts({ data }: { data: NasOverview }) {
  const f = data.facts;
  return (
    <section className="ov-card ov-list">
      <b className="ov-title">Fakten</b>
      {f.oldest && (
        <Row icon="Æ" label="Älteste Datei" to={`/dateien/${f.oldest.id}`}
          value={`${f.oldest.name} · ${new Date(f.oldest.modified).getFullYear()}`} />
      )}
      <Row icon="⌖" label="Fotos mit Ort" value={`${formatNumber(f.photos_located)} von ${formatNumber(f.photos)} Fotos`} />
      <Row icon="▣" label="Gelesene Seiten" value={`${formatNumber(f.pages)}, davon ${formatNumber(f.ocr_pages)} per OCR`} />
      <Row icon="Ⓓ" label="Doppelt belegt" to="/admin/doppelte" value={formatSize(f.duplicate_bytes)} />
      <Row icon="!" label="Nicht lesbar" value={`${formatNumber(f.unreadable)} ${f.unreadable === 1 ? 'Datei' : 'Dateien'}`} />
      <Row icon="◷" label="Lange unverändert"
        value={`${formatSize(f.unchanged_bytes)} seit über ${f.unchanged_years} Jahren`} />
    </section>
  );
}

/** The index rebuild (was on the old Übersicht): one quiet line under the overview. */
function Rebuild() {
  const status = useLoad(systemStatus);
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  return (
    <div className="ov-foot">
      {status.data && <span>Suchindex: {formatNumber(status.data.index_docs)} Einträge (Seiten, Folien, Normen)</span>}
      <button type="button" className="ov-link" onClick={() => setConfirm(true)}>Index neu aufbauen</button>
      {message && <span role="status">{message}</span>}
      <Modal radius="lg" opened={confirm} onClose={() => setConfirm(false)} title="Index neu aufbauen?" centered>
        <p style={{ marginTop: 0 }}>
          Dossra baut den Suchindex aus den gespeicherten Texten neu auf. Die Dateien werden nicht nochmals gelesen.
          Während des Aufbaus kann die Suche unvollständig sein.
        </p>
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={async () => {
            const r = await rebuildIndex();
            setConfirm(false);
            setMessage(r.queued ? 'Aufbau gestartet.' : 'Läuft schon.');
          }}>Neu aufbauen</button>
          <button type="button" className="open-button" onClick={() => setConfirm(false)}>Abbrechen</button>
        </div>
      </Modal>
    </div>
  );
}
