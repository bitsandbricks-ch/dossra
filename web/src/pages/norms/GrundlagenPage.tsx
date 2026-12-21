/**
 * /grundlagen (board "Idee 14: Grundlagen statt nur Normen"): norms, laws, the office's own rules and contracts in
 * one list, filtered by pack. Each row shows edition and status, whether the full text can be opened or only the
 * register entry exists, how many of your files cite it, and an open alert or a deadline under the title. Clicking
 * a row opens the side panel. Paid standards (SIA, SN, EN, ISO, DIN) stay register-only: never their text.
 *
 * Filters live in the URL: paket, status, herausgeber (provider: SIA, VKF, Fedlex ...), zitiert (ja | nein),
 * gruppe (herausgeber | paket: group the rows under headings), eintrag (the selected row).
 * Admins also get "Eintrag erfassen" and "CSV importieren"; editing an entry happens on /normen/:id.
 */
import { Menu } from '@mantine/core';
import { Fragment, useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { formatDate, formatNumber } from '../../format';
import {
  getGrundlage, listGrundlagen, NORM_STATUSES, packOf, PACKS, watchEntry,
  type GrundlageDetail, type GrundlageRow, type GrundlagenList,
} from './api';
import { ImportModal } from './EditionAndImport';
import { NormForm } from './NormForm';
import './grundlagen.css';

const GROUPS = [
  { key: 'herausgeber', label: 'Herausgeber' },
  { key: 'paket', label: 'Paket' },
] as const;

/** Rows under headings, in list order: [["SIA", rows], ["VKF", rows]]. Without a grouping: one group with no heading. */
export function groupRows(rows: GrundlageRow[], by: string | null): [string | null, GrundlageRow[]][] {
  if (by !== 'herausgeber' && by !== 'paket') return [[null, rows]];
  const groups = new Map<string, GrundlageRow[]>();
  for (const r of rows) {
    const key = by === 'paket' ? packOf(r.pack)?.label ?? r.pack : r.publisher;
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  const out = [...groups.entries()];
  return by === 'herausgeber' ? out.sort(([a], [b]) => a.localeCompare(b, 'de')) : out;
}

const CITED = [
  { key: 'ja', label: 'Zitiert' },
  { key: 'nein', label: 'Nicht zitiert' },
] as const;

/** "gültig" -> "gilt" (as in the mock: "2021 · gilt"). */
const STATUS_WORD: Record<string, string> = { gültig: 'gilt' };

/** "2021 · gilt", "2015 · wird ersetzt". Contracts show their edition line alone ("Rügefrist"). */
export function editionLine(r: { edition: string; status: string; pack: string; deadline: string | null }): string {
  if (r.pack === 'vertraege') return r.deadline ? `${r.edition} bis ${formatDate(r.deadline)}` : r.edition;
  return `${r.edition} · ${STATUS_WORD[r.status] ?? r.status}`;
}

export function GrundlagenPage() {
  const admin = isAdmin(useMe());
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const paket = params.get('paket');
  const status = params.get('status');
  const zitiert = params.get('zitiert');
  const herausgeber = params.get('herausgeber');
  const gruppe = params.get('gruppe');
  const q = params.get('q');
  const selected = params.get('eintrag');
  const [list, setList] = useState<GrundlagenList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [reload, setReload] = useState(0);

  const setParam = (key: string, value: string | null) =>
    setParams((p) => {
      const next = new URLSearchParams(p);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });

  useEffect(() => {
    let live = true;
    listGrundlagen({ paket, status, zitiert, herausgeber, q }).then(
      (r) => live && (setList(r), setError(null)),
      (e: Error) => live && setError(e.message),
    );
    return () => {
      live = false;
    };
  }, [paket, status, zitiert, herausgeber, q, reload]);

  const rows = list?.rows ?? [];
  // Nothing picked yet: show the first row, so the panel is never empty while there are entries.
  const current = selected ?? rows[0]?.id ?? null;

  return (
    <div className="gl">
      <div className="gl-list">
        <div className="gl-head">
          <h1>Grundlagen</h1>
          <span className="gl-sub">Normen, Gesetze, eigene Vorgaben und Verträge</span>
          {admin && (
            <span className="gl-admin">
              <button type="button" className="gl-soft" onClick={() => setImportOpen(true)}>CSV importieren</button>
              <button type="button" className="gl-soft" onClick={() => setFormOpen(true)}>Eintrag erfassen</button>
            </span>
          )}
        </div>

        <div className="gl-packs" role="group" aria-label="Pakete">
          <PackChip on={!paket} onClick={() => setParam('paket', null)}>
            Alle {list ? formatNumber(list.total) : ''}
          </PackChip>
          {PACKS.map((p) => (
            <PackChip key={p.key} on={paket === p.key} onClick={() => setParam('paket', paket === p.key ? null : p.key)}>
              {p.label} {list ? formatNumber(list.packs[p.key] ?? 0) : ''}
            </PackChip>
          ))}
          <span className="gl-spacer" />
          <PillMenu name="Status" value={status}>
            <Menu.Item onClick={() => setParam('status', null)} rightSection={!status ? '✓' : null}>Alle</Menu.Item>
            <Menu.Divider />
            {NORM_STATUSES.map((s) => (
              <Menu.Item key={s} onClick={() => setParam('status', s)} rightSection={status === s ? '✓' : null}>{s}</Menu.Item>
            ))}
          </PillMenu>
          <PillMenu name="Herausgeber" value={herausgeber}>
            <Menu.Item onClick={() => setParam('herausgeber', null)} rightSection={!herausgeber ? '✓' : null}>Alle</Menu.Item>
            <Menu.Divider />
            {Object.entries(list?.publishers ?? {}).map(([name, n]) => (
              <Menu.Item key={name} onClick={() => setParam('herausgeber', name)} rightSection={herausgeber === name ? '✓' : formatNumber(n)}>
                {name}
              </Menu.Item>
            ))}
          </PillMenu>
          <PillMenu name="Gruppieren" value={GROUPS.find((g) => g.key === gruppe)?.label ?? null}>
            <Menu.Item onClick={() => setParam('gruppe', null)} rightSection={!gruppe ? '✓' : null}>Nicht gruppieren</Menu.Item>
            <Menu.Divider />
            {GROUPS.map((g) => (
              <Menu.Item key={g.key} onClick={() => setParam('gruppe', g.key)} rightSection={gruppe === g.key ? '✓' : null}>
                Nach {g.label}
              </Menu.Item>
            ))}
          </PillMenu>
          <PillMenu name="Zitiert in meinen Dateien" value={CITED.find((c) => c.key === zitiert)?.label ?? null}>
            <Menu.Item onClick={() => setParam('zitiert', null)} rightSection={!zitiert ? '✓' : null}>Alle</Menu.Item>
            <Menu.Divider />
            {CITED.map((c) => (
              <Menu.Item key={c.key} onClick={() => setParam('zitiert', c.key)} rightSection={zitiert === c.key ? '✓' : null}>
                {c.label}
              </Menu.Item>
            ))}
          </PillMenu>
        </div>

        {message && <div className="notice" role="status">{message}</div>}
        {error && <div className="notice error" role="alert">{error}</div>}
        {list && rows.length === 0 && !error && (
          <div className="notice">
            <span className="label">Nicht gefunden</span>
            <div>Kein Eintrag passt zu diesem Filter.</div>
          </div>
        )}
        {rows.length > 0 && (
          <section className="gl-card" aria-label="Grundlagen">
            <table className="gl-table">
              <thead>
                <tr>
                  <th>Kürzel</th>
                  <th>Titel</th>
                  <th>Paket</th>
                  <th>Ausgabe</th>
                  <th>Text</th>
                  <th className="num">Zitiert in</th>
                </tr>
              </thead>
              <tbody>
                {groupRows(rows, gruppe).map(([heading, group]) => (
                  <Fragment key={heading ?? 'alle'}>
                    {heading && (
                      <tr className="gl-group">
                        <th colSpan={6} scope="rowgroup">
                          {heading} <span>{formatNumber(group.length)}</span>
                        </th>
                      </tr>
                    )}
                    {group.map((r) => (
                      <Row key={r.id} row={r} selected={r.id === current} onSelect={() => setParam('eintrag', r.id)} />
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </div>

      <aside className="gl-aside" aria-label="Eintrag">
        {current && <DetailPanel id={current} admin={admin} />}
      </aside>

      <NormForm norm={null} opened={formOpen} onClose={() => setFormOpen(false)}
        onSaved={(n) => {
          setFormOpen(false);
          navigate(`/normen/${n.id}`);
        }} />
      <ImportModal opened={importOpen} onClose={() => setImportOpen(false)}
        onDone={(count) => {
          setImportOpen(false);
          setMessage(`${count} ${count === 1 ? 'Eintrag' : 'Einträge'} importiert.`);
          setReload((x) => x + 1);
        }} />
    </div>
  );
}

function PackChip({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" className={on ? 'gl-pill on' : 'gl-pill'} aria-pressed={on} onClick={onClick}>
      {children}
    </button>
  );
}

function PillMenu({ name, value, children }: { name: string; value: string | null; children: ReactNode }) {
  return (
    <Menu position="bottom-end" shadow="md" radius="md">
      <Menu.Target>
        <button type="button" className={value ? 'gl-pill on' : 'gl-pill'} aria-label={value ? `${name}: ${value}` : name}>
          {value ? <>{name}: {value}</> : name} ▾
        </button>
      </Menu.Target>
      <Menu.Dropdown miw={180}>{children}</Menu.Dropdown>
    </Menu>
  );
}

/** The file page with the number marked and, if known, the page that cites it. */
export function citeHref(fileId: string, code: string, page: number | null): string {
  const p = new URLSearchParams({ q: `"${code}"` });
  if (page) p.set('seite', String(page));
  return `/dateien/${fileId}?${p.toString()}`;
}

/** The pack as a small coloured pill (colours from the mock). */
export function PackTag({ pack }: { pack: string }) {
  return <span className={`gl-tag pack-${pack}`}>{packOf(pack)?.chip ?? pack}</span>;
}

export function TextTag({ text }: { text: 'volltext' | 'register' }) {
  return text === 'volltext' ? <span className="gl-tag full">Volltext</span> : <span className="gl-tag reg">nur Register</span>;
}

function Row({ row, selected, onSelect }: { row: GrundlageRow; selected: boolean; onSelect: () => void }) {
  return (
    <tr className={selected ? 'selected' : undefined} onClick={onSelect}>
      <td className="code">
        <a href={`?eintrag=${row.id}`} aria-current={selected || undefined}
          onClick={(e) => {
            e.preventDefault();
            onSelect();
          }}>
          {row.code}
        </a>
        <div className="provider">{row.publisher}</div>
      </td>
      <td>
        <div className="title">{row.title}</div>
        {row.note && <div className="gl-note">● {row.note}</div>}
      </td>
      <td><PackTag pack={row.pack} /></td>
      <td className="edition">{editionLine(row)}</td>
      <td><TextTag text={row.text} /></td>
      <td className="num">{row.pack === 'eigene' || row.pack === 'vertraege' ? '—' : row.cited}</td>
    </tr>
  );
}

function DetailPanel({ id, admin }: { id: string; admin: boolean }) {
  const [d, setD] = useState<GrundlageDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let live = true;
    getGrundlage(id).then(
      (r) => live && (setD(r), setError(null)),
      (e: Error) => live && setError(e.message),
    );
    return () => {
      live = false;
    };
  }, [id, reload]);

  if (error) return <section className="gl-panel" role="alert">{error}</section>;
  if (!d || d.id !== id) return <section className="gl-panel" aria-busy="true" />;

  const watchUrl = d.full_text_url ?? d.viewer_url;
  async function watch() {
    if (!watchUrl) return;
    setBusy(true);
    try {
      await watchEntry({ name: `${d!.code} ${d!.title}`.slice(0, 200), url: watchUrl, norm_id: d!.id });
      setReload((x) => x + 1);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }

  const open = d.full_text_url
    ? <a className="gl-soft" href={d.full_text_url} target="_blank" rel="noreferrer">Volltext öffnen</a>
    : d.file_id
      ? <Link className="gl-soft" to={`/dateien/${d.file_id}`}>Volltext öffnen</Link>
      : d.viewer_url
        ? <a className="gl-soft" href={d.viewer_url} target="_blank" rel="noreferrer">Beim Herausgeber</a>
        : null;

  return (
    <section className="gl-panel">
      <div className="gl-panel-top">
        <Link to={`/normen/${d.id}`} className="code" title="Alle Angaben">{d.code}</Link>
        <PackTag pack={d.pack} />
        <span className="gl-spacer" />
        <TextTag text={d.text} />
      </div>
      <b className="gl-panel-title">{d.title}</b>
      {d.note && <div className="gl-note">● {d.note}</div>}
      <div className="gl-facts">
        <span>Herausgeber</span><span>{d.publisher}</span>
        {d.source && <><span>Quelle</span><span>{d.source}</span></>}
        <span>Ausgabe</span><span>{d.edition} · {d.status}</span>
        {d.valid_from && <><span>In Kraft</span><span>{formatDate(d.valid_from)}</span></>}
        {d.previous && <><span>Ersetzt</span><span>{d.previous}</span></>}
        {d.newer && <><span>Neuer</span><span><Link to={`/normen/${d.newer.id}`}>Ausgabe {d.newer.edition}</Link></span></>}
        {d.deadline && <><span>Frist</span><span>{formatDate(d.deadline)}</span></>}
      </div>
      <div className="label gl-cited-head">
        In deinen Dateien zitiert{d.cited.count > d.cited.files.length ? ` (${formatNumber(d.cited.count)})` : ''}
      </div>
      {d.cited.files.length === 0 && <div className="gl-empty">Nicht gefunden: keine deiner Dateien nennt {d.code}.</div>}
      {d.cited.files.map((f) => (
        <Link key={f.id} className="gl-file" to={citeHref(f.id, d.code, f.page)}>
          <span className="gl-ext">{f.ext.toUpperCase().slice(0, 4)}</span>
          <span className="gl-file-name">{f.name}</span>
          <span className="gl-where">{f.where}</span>
        </Link>
      ))}
      <div className="gl-actions">
        {admin && watchUrl && (
          <button type="button" className="primary-button" disabled={busy || d.watched} onClick={() => void watch()}>
            {d.watched ? 'Änderungen werden verfolgt' : 'Änderungen verfolgen'}
          </button>
        )}
        {open}
      </div>
      <div className="gl-fine">Bezahlte Normen (SIA, SN, ISO, DIN) nur als Register: Titel, Ausgabe, Status. Kein Normtext.</div>
    </section>
  );
}
