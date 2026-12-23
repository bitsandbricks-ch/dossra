/**
 * /admin/quellen/:id: the tab «Inhalt» of a source (board "Idee 5"). Counts for the whole source, chips to show only
 * problems, waiting files or files with only name and data (in the open folder and below), a folder tree with red problem counts, and the files of
 * one folder with their state in plain German and why.
 *
 * Everything comes from /api/admin/sources/<id>/content, filtered by the admin's own NAS groups like the folder
 * browser: what they cannot see is only counted ("N Dateien in Ordnern, die du nicht siehst").
 */
import { Menu } from '@mantine/core';
import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { formatBytes, formatDate, formatNumber } from '../../format';
import { sourceContent, type ContentFile, type SourceContent } from './api';
import { ErrorBox, Loading } from './common';
import { SourceFrame } from './SourceDetailPage';
import '../files/files.css';

const CHIPS: { key: string; label: string; count?: (t: SourceContent['totals']) => number }[] = [
  { key: 'alle', label: 'Alle' },
  { key: 'probleme', label: 'Probleme', count: (t) => t.problems },
  { key: 'wartet', label: 'Wartet', count: (t) => t.waiting },
  { key: 'nurname', label: 'Nur Name', count: (t) => t.names },
];
const CHANGED: { days: string; label: string }[] = [
  { days: '', label: 'Jederzeit' }, { days: '7', label: 'Letzte 7 Tage' }, { days: '30', label: 'Letzte 30 Tage' },
  { days: '365', label: 'Letztes Jahr' },
];
const TONE: Record<ContentFile['state'], string> = { indexed: 'green', names: 'grey', waiting: 'blue', problem: 'red' };

export function SourceContentPage() {
  const { id = '' } = useParams();
  return <SourceFrame id={id} tab="inhalt">{() => <Content id={id} />}</SourceFrame>;
}

function Content({ id }: { id: string }) {
  const [params, setParams] = useSearchParams();
  const pfad = params.get('pfad') ?? '';
  const zustand = params.get('zustand') ?? 'alle';
  const typ = params.get('typ') ?? '';
  const geaendert = params.get('geaendert') ?? '';
  const [name, setName] = useState(params.get('name') ?? '');
  const [data, setData] = useState<SourceContent | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  const query = { pfad, zustand, typ, geaendert, name: params.get('name') ?? '' };
  const key = JSON.stringify(query);
  useEffect(() => {
    let alive = true;
    setError(null);
    sourceContent(id, query).then((d) => alive && setData(d), (e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, key]);

  // Typing in the name filter updates the address after a short pause.
  useEffect(() => {
    const t = setTimeout(() => {
      if (name !== (params.get('name') ?? '')) change({ name });
    }, 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name]);

  function change(next: Record<string, string>) {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(next)) {
      if (v && !(k === 'zustand' && v === 'alle')) p.set(k, v);
      else p.delete(k);
    }
    setParams(p, { replace: !('pfad' in next) }); // folder steps go into the history, filters don't
  }
  const href = (path: string) => {
    const p = new URLSearchParams(params);
    if (path) p.set('pfad', path);
    else p.delete('pfad');
    return `?${p}`;
  };

  async function more() {
    if (!data) return;
    setLoadingMore(true);
    try {
      const next = await sourceContent(id, { ...query, offset: data.offset + data.files.length });
      setData({ ...next, files: [...data.files, ...next.files], offset: data.offset });
    } catch (e) {
      setError((e as Error).message);
    }
    setLoadingMore(false);
  }

  if (error && !data) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const t = data.totals;
  const here = data.levels[data.levels.length - 1];
  const parts = data.path ? data.path.split('/') : [];
  const parent = parts.slice(0, -1).join('/');
  const filtered = zustand !== 'alle' || typ || geaendert || query.name;

  return (
    <div className="sc">
      <dl className="card sc-stats">
        <div><dt>Dateien gesamt</dt><dd>{formatNumber(t.files)}</dd></div>
        <div><dt>im Index</dt><dd className="green">{formatNumber(t.indexed)}</dd></div>
        <div><dt>warten</dt><dd className="blue">{formatNumber(t.waiting)}</dd></div>
        <div><dt>nur Name und Daten</dt><dd>{formatNumber(t.names)}</dd></div>
        <div><dt>Probleme</dt><dd className={t.problems ? 'red' : ''}>{formatNumber(t.problems)}</dd></div>
        <div><dt>Ordner</dt><dd>{formatNumber(t.folders)}</dd></div>
      </dl>

      <div className="sc-filters">
        <div className="sc-chips" role="group" aria-label="Zustand">
          {CHIPS.map((c) => (
            <button key={c.key} type="button" className={`sc-chip${zustand === c.key ? ' on' : ''}${c.key === 'probleme' && t.problems ? ' warn' : ''}`}
              aria-pressed={zustand === c.key} onClick={() => change({ zustand: c.key })}>
              {c.label}{c.count && <span className="n">{formatNumber(c.count(t))}</span>}
            </button>
          ))}
        </div>
        <span className="grow" />
        <Menu position="bottom-end" radius="md" shadow="md">
          <Menu.Target>
            <button type="button" className={`filter-pill${typ ? ' on' : ''}`}>{typ ? typ.toUpperCase() : 'Dateityp'} ▾</button>
          </Menu.Target>
          <Menu.Dropdown miw={180}>
            <Menu.Item onClick={() => change({ typ: '' })}>Alle Typen</Menu.Item>
            {data.types.map((x) => (
              <Menu.Item key={x.ext} rightSection={<span className="mod-muted">{formatNumber(x.files)}</span>} onClick={() => change({ typ: x.ext })}>
                {x.ext.toUpperCase()}
              </Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>
        <Menu position="bottom-end" radius="md" shadow="md">
          <Menu.Target>
            <button type="button" className={`filter-pill${geaendert ? ' on' : ''}`}>
              {CHANGED.find((c) => c.days === geaendert)?.label.replace('Jederzeit', 'Geändert') ?? 'Geändert'} ▾
            </button>
          </Menu.Target>
          <Menu.Dropdown miw={180}>
            {CHANGED.map((c) => <Menu.Item key={c.days} onClick={() => change({ geaendert: c.days })}>{c.label}</Menu.Item>)}
          </Menu.Dropdown>
        </Menu>
        <input className="sc-name" type="search" placeholder="Im Ordner filtern …" aria-label="Im Ordner nach Namen filtern"
          value={name} onChange={(e) => setName(e.currentTarget.value)} />
      </div>

      <div className="sc-cols">
        <aside className="sc-side">
          <nav className="card folder-tree" aria-label="Ordner">
            <Tree data={data} level={0} depth={0} href={href} />
          </nav>
          {t.hidden > 0 && (
            <div className="sc-hidden">
              {formatNumber(t.hidden)} {t.hidden === 1 ? 'Datei liegt' : 'Dateien liegen'} in Ordnern, die du auf dem NAS nicht siehst.
              Sie werden nur gezählt.
            </div>
          )}
        </aside>

        <section className="card sc-list" aria-label="Dateien">
          <div className="sc-row sc-head">
            <span>Typ</span><span>Name</span><span>Zustand</span><span className="r">Grösse</span><span className="r">Geändert</span>
          </div>
          {data.path && (
            <Link to={href(parent)} className="sc-row sc-up">
              <span aria-hidden>↰</span><span>Eine Ebene hoch{parts.length > 1 ? `: ${parts[parts.length - 2]}` : ''}</span>
            </Link>
          )}
          {!filtered && here.folders.map((f) => (
            <Link key={f.path} to={href(f.path)} className="sc-row">
              <span><span className="ext">DIR</span></span>
              <span className="sc-name-cell"><b>{f.name}</b>{f.problems > 0 && <small className="red">{formatNumber(f.problems)} mit Fehlern</small>}</span>
              <span><span className="mod-chip tone-grey">Ordner</span></span>
              <span className="r mono">{formatNumber(f.files)} {f.files === 1 ? 'Datei' : 'Dateien'}</span>
              <span className="r mono">{f.modified ? formatDate(f.modified) : ''}</span>
            </Link>
          ))}
          {data.files.map((f) => (
            <Link key={f.id} to={`/dateien/${f.id}`} className={`sc-row${f.state === 'problem' ? ' problem' : ''}`}>
              <span><span className="ext">{f.ext.toUpperCase() || '–'}</span></span>
              <span className="sc-name-cell"><b>{f.name}</b><small>{f.folder ? `${f.folder} · ` : ''}{f.detail}</small></span>
              <span><span className={`mod-chip tone-${TONE[f.state]}`}>{f.label}</span></span>
              <span className="r mono">{formatBytes(f.size)}</span>
              <span className="r mono">{formatDate(f.modified)}</span>
            </Link>
          ))}
          {data.files.length === 0 && (filtered || here.folders.length === 0) && (
            <div className="sc-empty mod-muted">{filtered ? 'Nichts passt zu diesem Filter in diesem Ordner und darunter.' : 'Hier liegen keine Dateien.'}</div>
          )}
          <div className="sc-foot mod-muted">
            {formatNumber(data.files.length)} von {formatNumber(data.in_folder)} {filtered ? 'passenden Dateien in diesem Ordner und darunter' : 'Dateien in diesem Ordner'}
            {data.more && (
              <button type="button" className="ghost-button small" onClick={more} disabled={loadingMore}>
                {loadingMore ? 'Lädt …' : 'Mehr laden'}
              </button>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

/** One level of the tree, with the folder on the way down opened (as in the folder browser, plus problem counts). */
function Tree({ data, level, depth, href }: { data: SourceContent; level: number; depth: number; href: (p: string) => string }) {
  const lv = data.levels[level];
  const next = data.levels[level + 1];
  return (
    <>
      {level === 0 && (
        <Link to={href('')} className={`tree-row${data.path === '' ? ' current' : ''}`} aria-current={data.path === '' ? 'page' : undefined}>
          <span className="tree-caret" aria-hidden>▾</span><span className="tree-name">{data.source.name}</span>
          <span className="tree-count">{formatNumber(data.totals.files)}</span>
        </Link>
      )}
      {lv.folders.map((f) => {
        const open = next?.path === f.path;
        const current = data.path === f.path;
        return (
          <div key={f.path}>
            <Link to={href(f.path)} className={`tree-row${current ? ' current' : ''}`} style={{ paddingLeft: 8 + (depth + 1) * 16 }}
              aria-current={current ? 'page' : undefined}>
              <span className="tree-caret" aria-hidden>{open ? '▾' : '▸'}</span>
              <span className="tree-name">{f.name}</span>
              {f.problems > 0 && <span className="sc-problems" title={`${f.problems} mit Fehlern`}>● {formatNumber(f.problems)}</span>}
              <span className="tree-count">{formatNumber(f.files)}</span>
            </Link>
            {open && <Tree data={data} level={level + 1} depth={depth + 1} href={href} />}
          </div>
        );
      })}
    </>
  );
}
