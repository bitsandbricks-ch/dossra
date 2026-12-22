/**
 * /grundlagen (board "Idee 14: Grundlagen statt nur Normen"): norms, laws, the office's own rules and contracts in
 * one list, filtered by pack. Each row shows edition and status, whether the full text can be opened or only the
 * register entry exists, how many of your files cite it, and an open alert or a deadline under the title. Clicking
 * a row opens the side panel. "Volltext im Index" entries are searchable by their text; paid standards (SIA, SN, EN,
 * ISO, DIN) only from the office's own copy, while the office setting allows it.
 *
 * Filters live in the URL: paket, status, herausgeber (provider: SIA, VKF, Fedlex ...), zitiert (ja | nein),
 * gruppe (herausgeber | paket: group the rows under headings), eintrag (the selected row).
 * Admins also get "Eintrag erfassen", "CSV importieren", the office switch for paid full text, and in the panel
 * "Volltext indexieren" / "Nur Link"; editing an entry happens on /normen/:id.
 */
import { Menu } from '@mantine/core';
import { Fragment, useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { formatDate, formatNumber } from '../../format';
import {
  deleteCopy, getGrundlage, getGrundlagenSettings, listGrundlagen, nasPaths, NORM_STATUSES, packOf, PACKS,
  saveGrundlagenSettings, updateNorm, uploadCopy, watchEntry,
  type GrundlageDetail, type GrundlageRow, type GrundlagenList, type NasPath, type TextMode,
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
              <PaidMenu onChanged={() => setReload((x) => x + 1)} />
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

export function TextTag({ text }: { text: TextMode }) {
  if (text === 'index') return <span className="gl-tag full" title="Text im Index, mit Seitenzahl durchsuchbar">Volltext im Index</span>;
  return text === 'volltext' ? <span className="gl-tag link">Volltext-Link</span> : <span className="gl-tag reg">nur Register</span>;
}

/** "Volltext im Index" on or off for one entry (admins). Off deletes the stored text; the link stays. */
export function TextSwitch({ d, onChanged }: { d: GrundlageDetail; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function toggle(on: boolean) {
    setBusy(true);
    setError(null);
    try {
      await updateNorm(d.id, { text_indexed: on });
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }
  if (!d.full_text_url && !d.file_path && !d.upload_name) return null;
  return (
    <>
      <button type="button" className="gl-soft" disabled={busy} onClick={() => void toggle(!d.text_indexed)}
        title={d.text_indexed ? 'Text aus dem Index entfernen, Link und Datei bleiben' : 'Text laden und mit Seitenzahl durchsuchbar machen'}>
        {d.text_indexed ? 'Nur Link' : 'Volltext indexieren'}
      </button>
      {error && <div role="alert" className="gl-error">{error}</div>}
    </>
  );
}

/** Office setting: may paid standards (SIA, SN, ISO ...) be indexed in full from the office's own copies? */
function PaidMenu({ onChanged }: { onChanged: () => void }) {
  const [on, setOn] = useState<boolean | null>(null);
  useEffect(() => {
    getGrundlagenSettings().then((s) => setOn(s.paid_full_text), () => setOn(null));
  }, []);
  if (on === null) return null;
  async function set(value: boolean) {
    const s = await saveGrundlagenSettings({ paid_full_text: value });
    setOn(s.paid_full_text);
    onChanged();
  }
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <button type="button" className="gl-soft" aria-label="Einstellungen">Bezahlte Normen: {on ? 'Volltext erlaubt' : 'nur Register'}</button>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Item onClick={() => void set(true)} aria-checked={on}>Volltext aus eigenen Kopien erlauben</Menu.Item>
        <Menu.Item onClick={() => void set(false)} aria-checked={!on}>Nur Register (Text aller bezahlten Normen entfernen)</Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}

/** Where the office's own copy comes from (admins): an uploaded PDF, or a file or folder on the NAS. */
export function OwnCopy({ d, onChanged }: { d: GrundlageDetail; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [q, setQ] = useState('');
  const [options, setOptions] = useState<NasPath[]>([]);

  useEffect(() => {
    if (!picking || q.trim().length < 2) {
      setOptions([]);
      return;
    }
    let live = true;
    const t = setTimeout(() => nasPaths(q).then((r) => live && setOptions(r), () => live && setOptions([])), 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [picking, q]);

  async function run(step: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await step();
      setPicking(false);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="gl-copy">
      <div className="label">Eigene Kopie</div>
      {d.upload_name && (
        <div className="gl-copy-row">
          <span className="gl-ext">PDF</span>
          <span className="gl-file-name">{d.upload_name}</span>
          <button type="button" className="gl-link" disabled={busy} onClick={() => void run(() => deleteCopy(d.id))}>Entfernen</button>
        </div>
      )}
      {d.file_path && (
        <div className="gl-copy-row">
          <span className="gl-ext">NAS</span>
          <span className="gl-file-name">{d.file_path}</span>
          <button type="button" className="gl-link" disabled={busy}
            onClick={() => void run(() => updateNorm(d.id, { file_path: null }))}>Lösen</button>
        </div>
      )}
      <div className="gl-copy-actions">
        <label className={`gl-soft${busy ? ' disabled' : ''}`}>
          {d.upload_name ? 'Neues PDF hochladen' : 'PDF hochladen'}
          <input type="file" accept="application/pdf,.pdf" hidden disabled={busy} aria-label="PDF hochladen"
            onChange={(e) => {
              const f = e.currentTarget.files?.[0];
              e.currentTarget.value = '';
              if (f) void run(() => uploadCopy(d.id, f));
            }} />
        </label>
        <button type="button" className="gl-soft" disabled={busy} onClick={() => setPicking((x) => !x)}>
          Mit NAS verknüpfen
        </button>
      </div>
      {picking && (
        <div className="gl-picker">
          <input className="gl-picker-input" autoFocus placeholder="Datei oder Ordner suchen, z.B. Normen/SIA" value={q}
            aria-label="Datei oder Ordner auf dem NAS" onChange={(e) => setQ(e.currentTarget.value)} />
          {options.map((o) => (
            <button type="button" key={`${o.kind}:${o.path}`} className="gl-picker-row" disabled={busy}
              onClick={() => void run(() => updateNorm(d.id, { file_path: o.path, text_indexed: true }))}>
              <span className="gl-ext">{o.kind === 'ordner' ? 'ORD' : 'DAT'}</span>
              <span className="gl-file-name">{o.path}</span>
              {o.kind === 'ordner' && <span className="gl-where">{o.files} Dateien</span>}
            </button>
          ))}
          {q.trim().length >= 2 && options.length === 0 && <div className="gl-empty">Nicht gefunden.</div>}
        </div>
      )}
      {error && <div role="alert" className="gl-error">{error}</div>}
    </div>
  );
}

export function textLine(d: GrundlageDetail): string | null {
  if (!d.text_indexed) return null;
  if (d.text_status === 'geladen') return `${d.text_pages} Seiten im Index${d.text_loaded_at ? `, geladen ${formatDate(d.text_loaded_at)}` : ''}`;
  if (d.text_status === 'fehler') return `Nicht geladen: ${d.text_error ?? 'Fehler'}`;
  return 'Wird geladen …';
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

  const [missing, setMissing] = useState(false);
  const [params] = useSearchParams();

  useEffect(() => {
    let live = true;
    setError(null);
    setMissing(false);
    getGrundlage(id).then(
      (r) => live && setD(r),
      (e: Error) => {
        if (!live) return;
        if (e instanceof ApiError && (e.status === 404 || e.status === 422)) setMissing(true);
        else setError(e.message);
      },
    );
    return () => {
      live = false;
    };
  }, [id, reload]);

  if (missing) {
    // An old link (?eintrag=...) to an entry that was deleted or imported anew under another id.
    const rest = new URLSearchParams(params);
    rest.delete('eintrag');
    return (
      <section className="gl-panel" role="status">
        <b className="gl-panel-title">Nicht gefunden</b>
        <div className="gl-empty">Diesen Eintrag gibt es nicht mehr im Register. Er wurde gelöscht oder neu importiert.</div>
        <Link className="gl-soft" to={`/grundlagen${rest.toString() ? `?${rest}` : ''}`}>Zur Liste</Link>
      </section>
    );
  }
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

  const open = d.upload_url
    ? <a className="gl-soft" href={d.upload_url} target="_blank" rel="noreferrer">Volltext öffnen</a>
    : d.file_id
      ? <Link className="gl-soft" to={`/dateien/${d.file_id}`}>Volltext öffnen</Link>
      : d.folder
        ? <Link className="gl-soft" to={`/?q=*&quelle=${d.folder.source_id}&ordner=${encodeURIComponent(d.folder.path)}`}>Ordner öffnen</Link>
        : d.full_text_url
          ? <a className="gl-soft" href={d.full_text_url} target="_blank" rel="noreferrer">Volltext öffnen</a>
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
        {textLine(d) && <><span>Volltext</span><span>{textLine(d)}</span></>}
        {d.licence_note && <><span>Lizenz</span><span className="gl-licence">{d.licence_note}</span></>}
      </div>
      <div className="label gl-cited-head">
        In deinen Dateien zitiert{(d.cited?.count ?? 0) > (d.cited?.files ?? []).length ? ` (${formatNumber(d.cited.count)})` : ''}
      </div>
      {(d.cited?.files ?? []).length === 0 && <div className="gl-empty">Nicht gefunden: keine deiner Dateien nennt {d.code}.</div>}
      {(d.cited?.files ?? []).map((f) => (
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
        {admin && <TextSwitch d={d} onChanged={() => setReload((x) => x + 1)} />}
        <Link className="gl-soft" to={`/normen/${d.id}`}>Alle Angaben</Link>
      </div>
      {admin && <OwnCopy d={d} onChanged={() => setReload((x) => x + 1)} />}
      <div className="gl-fine">
        {d.paid
          ? 'Bezahlte Norm: Volltext nur aus der eigenen Kopie des Büros, der Text bleibt im Büro.'
          : 'Volltext im Index: Treffer nennen Seite und Ausgabe. Hilfe zur Recherche, keine Prüfung der Einhaltung.'}
      </div>
    </section>
  );
}
