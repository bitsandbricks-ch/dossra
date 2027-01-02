/**
 * The folder browser (spec board "Idee 7"): /dateien lists the sources, /dateien/ordner/<source id>?pfad=… one folder.
 *
 * Left: the folder tree down to this folder (each level with its subfolders and visible file counts). Right: the
 * subfolders and files in it. With a search (`q`, kept from the results) each file and subfolder shows how many
 * matches it has, files without one are faded, and "Nur Treffer" hides them. The pill "Suche: «…» ×" shows that search
 * and ends it. `datei` marks the file you came from.
 *
 * Everything comes from /api/folders, which lists only what the NAS lets this person see: a locked folder is
 * missing, not greyed out, and opening one answers "Ordner nicht gefunden" like a folder that does not exist.
 */
import { Loader } from '@mantine/core';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, search } from '../../api';
import { formatDate, formatNumber } from '../../format';
import { useSearchPath } from '../../shell/nav';
import { lastSearch } from '../search/lastSearch';
import { fileHref } from './api';
import { crumbs, folder as loadFolder, folderHref, folderOf, folderSources, type Folder, type FolderSource } from './folders';
import './files.css';

/** Matches per file id and per subfolder path, from one search inside the folder. */
interface Matches {
  files: Record<string, number>;
  folders: Record<string, number>;
  total: number;
}

export function FolderSourcesPage() {
  const [sources, setSources] = useState<FolderSource[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  useEffect(() => {
    folderSources().then((r) => setSources(r.sources), (e) => setFailure(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.'));
  }, []);
  if (failure) return <div className="notice" role="alert">{failure}</div>;
  if (!sources) return <Loader color="dark" size="sm" aria-label="Lädt" />;
  return (
    <div className="folder-page fade">
      <div className="folder-head"><h1>Dateien</h1></div>
      {sources.length === 0 ? (
        <div className="notice">
          <span className="label">Keine Dateien</span>
          <div>Du siehst noch keine Dateien. Entweder ist keine Quelle eingerichtet, oder deine NAS-Gruppen geben dir keinen Ordner frei.</div>
        </div>
      ) : (
        <section className="folder-card" aria-label="Quellen">
          <table className="folder-table">
            <thead><tr><th>Typ</th><th>Quelle</th><th>Dateien</th></tr></thead>
            <tbody>
              {sources.map((x) => (
                <tr key={x.id}>
                  <td><span className="ext">NAS</span></td>
                  <td><Link to={folderHref(x.id, '')} className="folder-name">{x.name}</Link></td>
                  <td className="mono">{formatNumber(x.files)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}

export function FolderPage() {
  const { sourceId = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const searchPath = useSearchPath();
  const path = params.get('pfad') ?? '';
  const q = params.get('q') ?? '';
  const cameFrom = params.get('datei');
  const onlyMatches = q.trim() !== '' && params.get('nur') === 'treffer';
  const [data, setData] = useState<Folder | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [matches, setMatches] = useState<Matches | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    setFailure(null);
    loadFolder(sourceId, path, ctrl.signal).then(setData, (e) => {
      if (ctrl.signal.aborted) return;
      setData(null);
      setFailure(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.');
    });
    return () => ctrl.abort();
  }, [sourceId, path]);

  // With a search: one search in this folder and its subfolders, counted per file and per subfolder.
  useEffect(() => {
    setMatches(null);
    if (!q.trim()) return;
    const ctrl = new AbortController();
    search({ q, quelle: [sourceId], ordner: path || null, kopien: true, limit: 1000 }, ctrl.signal).then((r) => {
      const out: Matches = { files: {}, folders: {}, total: r.documents };
      for (const h of r.hits) {
        const at = folderOf(h.path);
        if (at === path) out.files[h.id] = h.places ?? 1;
        else {
          const child = (path ? at.slice(path.length + 1) : at).split('/')[0];
          const key = path ? `${path}/${child}` : child;
          out.folders[key] = (out.folders[key] ?? 0) + 1;
        }
      }
      setMatches(out);
    }, () => undefined); // without counts the folder still shows
    return () => ctrl.abort();
  }, [q, sourceId, path]);

  if (failure) {
    return (
      <div className="notice" role="alert">
        <span className="label">Ordner nicht gefunden</span>
        <div>{failure} Vielleicht wurde er verschoben, oder das NAS gibt ihn dir nicht frei.</div>
        <Link to="/dateien">Alle Quellen</Link>
      </div>
    );
  }
  if (!data) return <Loader color="dark" size="sm" aria-label="Lädt" />;

  const here = data.levels[data.levels.length - 1];
  const parts = crumbs(data.path);
  const go = (to: string) => folderHref(sourceId, to, { q });
  const name = parts.length ? parts[parts.length - 1].name : data.source.name;
  const fileCount = data.files.length + (data.more_files ? '+' : '');
  const folders = here.folders.filter((f) => !onlyMatches || matches?.folders[f.path]);
  const files = data.files.filter((f) => !onlyMatches || matches?.files[f.id]);
  const matchedFiles = matches ? Object.keys(matches.files).length : 0;
  const faded = (n: number | undefined) => (matches && !n ? 'faded' : undefined);
  const setOnly = (on: boolean) => {
    const next = new URLSearchParams(params);
    if (on) next.set('nur', 'treffer');
    else next.delete('nur');
    setParams(next, { replace: true });
  };

  const clearSearch = () => {
    const next = new URLSearchParams(params);
    next.delete('q');
    next.delete('nur');
    setParams(next, { replace: true });
  };

  async function copyPath() {
    const text = [data!.source.name, data!.path].filter(Boolean).join('/');
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="folder-page fade">
      <div className="folder-head">
        <nav aria-label="Ordnerpfad" className="folder-crumbs">
          <Link to="/dateien">Dateien</Link>
          <span className="crumb-sep" aria-hidden>›</span>
          {parts.length ? <Link to={go('')}>{data.source.name}</Link> : <b aria-current="page">{data.source.name}</b>}
          {parts.map((p, i) => (
            <span key={p.path} className="crumb-part">
              <span className="crumb-sep" aria-hidden>›</span>
              {i === parts.length - 1 ? <b aria-current="page">{p.name}</b> : <Link to={go(p.path)}>{p.name}</Link>}
            </span>
          ))}
        </nav>
        <span className="grow" />
        {data.project && (
          <Link to={`/projekte/${data.project.id}`} className="folder-project">
            Projekt <span className="pnr">{data.project.number}</span> {data.project.name}
          </Link>
        )}
        <button type="button" className="btn-outline quiet" onClick={() => void copyPath()}>{copied ? 'Kopiert' : 'NAS-Pfad kopieren'}</button>
        {q && <Link className="btn-outline" to={`${searchPath}?${lastSearch(q)}`}>← Zurück zu den Treffern</Link>}
      </div>

      <div className="folder-cols">
        <aside className="folder-side">
          <section className="folder-card folder-tree" aria-label="Ordner">
            <TreeLevel data={data} level={0} depth={0} go={go} />
          </section>
          <section className="folder-card folder-hint">
            <b>Du siehst nur Ordner, die das NAS dir zeigt.</b> Gesperrte Ordner fehlen ganz.
            {q ? null : <div>Tipp: Die Suche oben sucht in diesem Ordner und seinen Unterordnern.</div>}
          </section>
        </aside>

        <section className="folder-card folder-list" aria-label={`Inhalt von ${name}`}>
          <div className="folder-list-head">
            {q && (
              <button type="button" className="filter-pill on" title="Suche löschen und alle Dateien normal zeigen"
                aria-label={`Suche «${q}» löschen`} onClick={clearSearch}>
                Suche: «{q}» <span aria-hidden>×</span>
              </button>
            )}
            {matches ? (
              <><b>{matchedFiles} von {fileCount} Dateien</b><span className="muted">passen zur Suche</span></>
            ) : (
              <><b>{fileCount} {data.files.length === 1 ? 'Datei' : 'Dateien'}</b>{here.folders.length > 0 && <span className="muted">· {here.folders.length} {here.folders.length === 1 ? 'Ordner' : 'Ordner'}</span>}</>
            )}
            <span className="grow" />
            {matches && (
              <span className="seg" role="group" aria-label="Zeigen">
                <button type="button" aria-pressed={!onlyMatches} onClick={() => setOnly(false)}>Alle zeigen</button>
                <button type="button" aria-pressed={onlyMatches} onClick={() => setOnly(true)}>Nur Treffer</button>
              </span>
            )}
            {q && (
              <Link className="folder-as-search" to={`${searchPath}?${new URLSearchParams({ q, quelle: sourceId, ...(path ? { ordner: path } : {}) })}`}>
                Als Suche zeigen
              </Link>
            )}
          </div>
          <table className="folder-table">
            <thead><tr><th>Typ</th><th>Name</th>{matches && <th>Suche</th>}<th>Geändert</th></tr></thead>
            <tbody>
              {parts.length > 0 && (
                <tr className="up" onClick={() => navigate(go(parts.length > 1 ? parts[parts.length - 2].path : ''))}>
                  <td aria-hidden>↰</td>
                  <td colSpan={matches ? 3 : 2}>
                    <Link to={go(parts.length > 1 ? parts[parts.length - 2].path : '')}>
                      Eine Ebene hoch: {parts.length > 1 ? parts[parts.length - 2].name : data.source.name}
                    </Link>
                  </td>
                </tr>
              )}
              {folders.map((f) => (
                <tr key={f.path} className={faded(matches?.folders[f.path])} onClick={() => navigate(go(f.path))}>
                  <td><span className="ext">DIR</span></td>
                  <td>
                    <Link to={go(f.path)} className="folder-name" onClick={(e) => e.stopPropagation()}>{f.name}</Link>
                    <div className="sub">{formatNumber(f.files)} {f.files === 1 ? 'Datei' : 'Dateien'}</div>
                  </td>
                  {matches && <td>{matches.folders[f.path] ? <span className="hit-badge">{matches.folders[f.path]} Treffer</span> : null}</td>}
                  <td />
                </tr>
              ))}
              {files.map((f) => {
                const n = matches?.files[f.id];
                return (
                  <tr key={f.id} className={[faded(n), f.id === cameFrom ? 'came-from' : ''].filter(Boolean).join(' ') || undefined}
                    onClick={() => navigate(fileHref(f.id, q))}>
                    <td><span className="ext">{f.ext.toUpperCase() || '–'}</span></td>
                    <td>
                      <Link to={fileHref(f.id, q)} className="folder-name" onClick={(e) => e.stopPropagation()}>{f.name}</Link>
                      {f.id === cameFrom && <span className="came-from-note">← von hier gekommen</span>}
                      <div className="sub">{fileLine(f)}</div>
                    </td>
                    {matches && <td>{n ? <span className="hit-badge">{n} Treffer</span> : null}</td>}
                    <td className="mono">{formatDate(f.modified)}</td>
                  </tr>
                );
              })}
              {folders.length + files.length === 0 && (
                <tr><td colSpan={matches ? 4 : 3} className="muted">{onlyMatches ? 'Hier passt nichts zur Suche.' : 'Dieser Ordner ist leer.'}</td></tr>
              )}
            </tbody>
          </table>
          {data.more_files && <div className="folder-more muted">Es werden die ersten 1000 Dateien gezeigt. Suche im Ordner, um den Rest zu finden.</div>}
        </section>
      </div>
    </div>
  );
}

/** "18 Seiten", "Scan, per OCR gelesen", "Nur Name durchsuchbar". */
function fileLine(f: Folder['files'][number]): string {
  if (!f.text_searched) return f.text_note ?? 'Nur Name durchsuchbar';
  const pages = f.pages > 1 ? `${f.pages} Seiten` : '';
  return [pages, f.ocr ? 'Scan, per OCR gelesen' : ''].filter(Boolean).join(' · ');
}

/** One level of the tree: its folders, and the one on the way down opened with the next level below it. */
function TreeLevel({ data, level, depth, go }: { data: Folder; level: number; depth: number; go: (path: string) => string }) {
  const lv = data.levels[level];
  const next = data.levels[level + 1];
  return (
    <>
      {level === 0 && (
        <Link to={go('')} className={`tree-row${data.path === '' ? ' current' : ''}`} style={{ paddingLeft: 8 }}
          aria-current={data.path === '' ? 'page' : undefined}>
          <span className="tree-caret" aria-hidden>▾</span>{data.source.name}
        </Link>
      )}
      {lv.folders.map((f) => {
        const open = next?.path === f.path;
        const current = data.path === f.path;
        return (
          <div key={f.path}>
            <Link to={go(f.path)} className={`tree-row${current ? ' current' : ''}`} style={{ paddingLeft: 8 + (depth + 1) * 16 }}
              aria-current={current ? 'page' : undefined}>
              <span className="tree-caret" aria-hidden>{open ? '▾' : '▸'}</span>
              <span className="tree-name">{f.name}</span>
              <span className="tree-count">{formatNumber(f.files)}</span>
            </Link>
            {open && <TreeLevel data={data} level={level + 1} depth={depth + 1} go={go} />}
          </div>
        );
      })}
    </>
  );
}
