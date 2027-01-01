/**
 * The file details page, /dateien/<id>?q=<words>&wort=<words>&seite=<page>. Built to the mock "Dateiansicht mit Viewer".
 *
 * Left: search inside the file. The server searches the text Dossra read (OCR for scans), so the list of pages
 * with hits also works for scans; pdf.js marks the same words in the page and steps through them.
 * Middle: the viewer. PDFs and converted Word/Excel/PowerPoint files in pdf.js, images as they are, everything else
 * as the extracted text page by page. IFC models in 3D (IfcViewer), DXF drawings as an SVG made on the server.
 * Right: the title block with type, size, dates, project, text layer and path.
 *
 * `q` is the office search you came from: it leads back to the results and into the folders. `wort` is the search
 * inside this file. It starts with the words of `q`, and changing or clearing it never changes `q`.
 *
 * The search page opens this page with the search words and the page of the best hit (fileHref in api.ts).
 */
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom';
import { backLink, cameFrom } from '../../shell/cameFrom';
import { ApiError } from '../../api';
import { snippetParts } from '../../format';
import { downloadUrl, fileDetails, previewUrl, searchInFile, type FileDetails, type FileSearchResult } from './api';
import { folderHref } from './folders';
import { detectOs, openAction } from './openOnNas';
import { IfcViewer, type IfcElementInfo, type IfcViewerHandle } from './IfcViewer';
import { PdfViewer, type OutlineItem, type PdfViewerHandle } from './PdfViewer';
import { FileFacts } from './FileFacts';
import { HitExcerpt } from './HitExcerpt';
import { PathCrumbs } from './PathCrumbs';
import { TextPages } from './TextPages';
import { FileTags } from '../tags/FileTags';
import { AnswerLinks, useAnswersCiting } from '../chat/AnswerLinks';
import { lastSearch } from '../search/lastSearch';
import { useSearchPath } from '../../shell/nav';
import './files.css';

export function FilePage() {
  const { id = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  // Empty but present (wort=) means the search in the file was cleared, so it does not fall back to q.
  const word = params.get('wort') ?? q;
  const searchPath = useSearchPath();
  const here = useLocation();
  // Back to the page the person came from (search, a project, the saved searches …), named after it.
  // Worked out once per opened file: searching inside the file changes ?q, which is not a new place.
  // Opened straight from a link with a search (?q=), the way back is that search as it was (lastSearch.ts).
  const back = useMemo(() => {
    const from = cameFrom(here.pathname + here.search);
    return from === null && q ? { to: `${searchPath}?${lastSearch(q)}`, label: 'Zurück zu den Treffern' } : backLink(from, searchPath);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const startPage = Number(params.get('seite')) || null;

  const [file, setFile] = useState<FileDetails | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState(word);
  const [result, setResult] = useState<FileSearchResult | null>(null);
  const [page, setPage] = useState<{ no: number; of: number }>({ no: startPage ?? 1, of: 0 });
  // Matches the viewer itself marks: words in the PDF text layer, or elements in the IFC model.
  const [viewMatches, setViewMatches] = useState({ current: 0, total: 0 });
  const [hitIndex, setHitIndex] = useState(0); // used when pdf.js finds nothing (scans) or there is no PDF
  const [outline, setOutline] = useState<OutlineItem[]>([]);
  const [scale, setScale] = useState(100);
  const [copied, setCopied] = useState(false);
  const [element, setElement] = useState<IfcElementInfo | null>(null);
  const [zoom, setZoom] = useState(1); // DXF drawing and images (1 = fit for images)
  // With hits: "treffer" shows only the part of the page around the current hit (no scroll bar, Mike); "ganz" the
  // whole document in the viewer. Without a search there is only the whole document.
  const [view, setView] = useState<'treffer' | 'ganz'>('treffer');
  const answers = useAnswersCiting('datei', id);
  const viewer = useRef<PdfViewerHandle>(null);
  const model = useRef<IfcViewerHandle>(null);

  useEffect(() => {
    let alive = true;
    setFile(null);
    setError(null);
    fileDetails(id).then(
      (f) => alive && setFile(f),
      (e) => alive && setError(e instanceof ApiError && e.status === 404
        ? 'Diese Datei ist für dein Konto auf dem NAS gesperrt oder nicht mehr da.'
        : 'Die Datei konnte nicht geladen werden.'),
    );
    return () => {
      alive = false;
    };
  }, [id]);

  // Search inside the file whenever the words in the address change.
  useEffect(() => {
    setDraft(word);
    setHitIndex(0);
    if (!word.trim()) {
      setResult(null);
      viewer.current?.find([]);
      model.current?.find([]);
      return;
    }
    const ctrl = new AbortController();
    searchInFile(id, word, ctrl.signal).then(
      (r) => {
        setResult(r);
        // Opened from the search at the page of the best hit (?seite=): the "Treffer" view starts there.
        setHitIndex(Math.max(0, r.pages.findIndex((h) => h.no === startPage)));
        viewer.current?.find(r.terms);
        model.current?.find(r.terms);
      },
      () => setResult(null),
    );
    return () => ctrl.abort();
  }, [id, word]);

  const kind = file?.preview.kind;
  const is3d = kind === 'model';
  const hitView = (kind === 'pdf' || kind === 'text') && view === 'treffer' && (result?.pages.length ?? 0) > 0;
  const usePdfFind = ((kind === 'pdf' && !hitView) || is3d) && viewMatches.total > 0;
  const finder = is3d ? model.current : viewer.current;
  const hits = result?.pages ?? [];
  const terms = useMemo(() => result?.terms ?? [], [result]);

  const searchFor = (text: string) => {
    const next = new URLSearchParams(params);
    if (text || q) next.set('wort', text);
    else next.delete('wort');
    next.delete('seite');
    setParams(next, { replace: true });
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    searchFor(draft.trim());
  };

  const goToPage = (no: number) => {
    if (kind === 'pdf') viewer.current?.goToPage(no);
    setPage((p) => ({ ...p, no }));
  };

  const step = (dir: 1 | -1) => {
    if (usePdfFind) {
      if (dir > 0) finder?.next();
      else finder?.previous();
      return;
    }
    if (!hits.length) return;
    const i = (hitIndex + dir + hits.length) % hits.length;
    setHitIndex(i);
    goToPage(hits[i].no);
  };

  const openHit = (i: number) => {
    setHitIndex(i);
    // A converted Office file has other page breaks than the extracted text: there, step through the marks instead.
    if (is3d || (kind === 'pdf' && file?.preview.source === 'converted' && usePdfFind)) finder?.next();
    else goToPage(hits[i].no);
  };

  const copyPath = async () => {
    if (!file) return;
    try {
      await navigator.clipboard.writeText(openAction(detectOs(), file.open_url, file.path).copy);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      setCopied(false);
    }
  };

  if (error) {
    return (
      <div className="notice">
        <span className="label">Datei</span>
        <div>{error}</div>
        <Link to={back.to}>{back.label}</Link>
      </div>
    );
  }
  if (!file) return <div className="notice">Datei wird geladen …</div>;

  const action = openAction(detectOs(), file.open_url, file.path);
  // Images, videos and IFC models are looked at, not searched (Mike): no search card, the viewer gets the room.
  const isMedia = kind === 'image' || kind === 'video' || kind === 'model';
  const counter = usePdfFind
    ? `${viewMatches.current} / ${viewMatches.total} ${is3d ? (viewMatches.total === 1 ? 'Element' : 'Elemente') : 'Stellen'}`
    : result ? `${hits.length ? hitIndex + 1 : 0} / ${hits.length} ${hits.length === 1 ? 'Seite' : 'Seiten'}` : '';
  const currentHitPage = usePdfFind ? page.no : hits[hitIndex]?.no;

  return (
    <div className="file-page fade">
      <header className="file-head">
        <Link className="back" to={back.to}>← {back.label}</Link>
        <span className="sep" aria-hidden="true">|</span>
        {/* The source and each folder as a link into the folder browser (board "Idee 7b"). */}
        <div className="file-crumbs">
          <PathCrumbs sourceId={file.source?.id} sourceName={file.source?.name} path={file.path} fileId={file.id} q={q}
            variant="nav" withFile={false} />
          <span className="crumb-sep" aria-hidden="true">›</span>
        </div>
        <h1 title={file.name}>{file.name}</h1>
        <div className="grow" />
        {file.source && (
          <Link className="btn-outline" to={folderHref(file.source.id, file.folder, { datei: file.id, q })}>Im Ordner anzeigen</Link>
        )}
        {action.label && !action.href ? (
          <button type="button" className="btn-solid" onClick={copyPath}>{copied ? action.copied : action.label}</button>
        ) : (
          <button type="button" className="btn-outline" onClick={copyPath}>{copied ? action.copied : 'Pfad kopieren'}</button>
        )}
        {action.href && <a className="btn-solid" href={action.href}>{action.label}</a>}
      </header>

      <div className="file-cols">
        {!isMedia && (
          <aside className="file-search" aria-label="In der Datei suchen">
            <div className="file-label">In der Datei suchen</div>
            {file.searchable ? (
              <>
              <form role="search" onSubmit={submit}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                  <circle cx="11" cy="11" r="7" />
                  <path d="m20 20-4-4" />
                </svg>
                <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Wort in der Datei" aria-label="Wort in der Datei" />
                {(draft || word) && (
                  <button type="button" className="find-clear" aria-label="Suche in der Datei löschen" title="Suche in der Datei löschen"
                    onClick={() => {
                      setDraft('');
                      searchFor('');
                    }}>×</button>
                )}
              </form>
              {result && (
                <div className="find-count">
                  <span aria-live="polite">{counter}</span>
                  <span className="arrows">
                    <button type="button" aria-label="Vorherige Stelle" onClick={() => step(-1)} disabled={!hits.length && !usePdfFind}>↑</button>
                    <button type="button" aria-label="Nächste Stelle" onClick={() => step(1)} disabled={!hits.length && !usePdfFind}>↓</button>
                  </span>
                </div>
              )}
              {result && hits.length === 0 && <div className="empty">In dieser Datei nicht gefunden.</div>}
              {hits.length > 0 && (
                <div className="hit-list">
                  {hits.map((h, i) => (
                    <button key={h.no} type="button" className={h.no === currentHitPage ? 'on' : undefined} onClick={() => openHit(i)}
                      aria-current={h.no === currentHitPage ? 'true' : undefined}>
                      <span className="pg">{/^\d+$/.test(h.label) ? `S. ${h.label}` : h.label}</span>
                      <span className="tx">
                        {snippetParts(h.snippet).map((p, j) => (p.hit ? <b key={j}>{p.text}</b> : <span key={j}>{p.text}</span>))}
                        {h.count > 1 && <span style={{ color: 'var(--d-faint)' }}> ({h.count}×)</span>}
                      </span>
                    </button>
                  ))}
                </div>
              )}
              </>
            ) : (
              <div className="not-searchable" role="status">
                <b>{notSearchable(file).title}</b> {notSearchable(file).text}
              </div>
            )}
            {outline.length > 0 && (
              <>
                <div className="file-label" style={{ marginTop: 8 }}>Inhalt</div>
                <div className="toc">
                  {outline.map((o, i) => (
                    <button key={i} type="button" onClick={() => viewer.current?.goToOutline(o)}>{o.title}</button>
                  ))}
                </div>
              </>
            )}
          </aside>
        )}

        <section className="file-view" aria-label="Vorschau">
          <div className="view-bar">
            {(kind === 'pdf' || kind === 'text') && hits.length > 0 && (
              <span className="seg" role="group" aria-label="Ansicht">
                <button type="button" className={hitView ? 'on' : undefined} aria-pressed={hitView} onClick={() => setView('treffer')}>Treffer</button>
                <button type="button" className={!hitView ? 'on' : undefined} aria-pressed={!hitView} onClick={() => {
                  setViewMatches({ current: 0, total: 0 });
                  setView('ganz');
                }}>Ganzes Dokument</button>
              </span>
            )}
            {!hitView && page.of > 0 && (
              <span>Seite <b>{page.no}</b> / {page.of}</span>
            )}
            {kind === 'pdf' && !hitView && (
              <>
                <span className="bar-sep">|</span>
                <span className="zoom">
                  <button type="button" aria-label="Verkleinern" onClick={() => viewer.current?.zoom(-1)}>−</button>
                  {scale} %
                  <button type="button" aria-label="Vergrössern" onClick={() => viewer.current?.zoom(1)}>+</button>
                </span>
                <span className="bar-sep">|</span>
                <span>Text auswählbar</span>
              </>
            )}
            {kind === 'model' && (
              <button type="button" className="bar-link" onClick={() => model.current?.fit()}>Alles zeigen</button>
            )}
            {kind === 'image' && (
              <>
                <span className="zoom">
                  <button type="button" aria-label="Verkleinern" onClick={() => setZoom((z) => Math.max(1, z / 1.5))}>−</button>
                  {zoom === 1 ? 'Eingepasst' : `${Math.round(zoom * 100)} %`}
                  <button type="button" aria-label="Vergrössern" onClick={() => setZoom((z) => Math.min(8, z * 1.5))}>+</button>
                </span>
                {zoom !== 1 && <button type="button" className="bar-link" onClick={() => setZoom(1)}>Einpassen</button>}
              </>
            )}
            {kind === 'drawing' && (
              <span className="zoom">
                <button type="button" aria-label="Verkleinern" onClick={() => setZoom((z) => Math.max(0.5, z / 1.5))}>−</button>
                {Math.round(zoom * 100)} %
                <button type="button" aria-label="Vergrössern" onClick={() => setZoom((z) => Math.min(8, z * 1.5))}>+</button>
              </span>
            )}
            <span className="grow" />
            <span className="kind">{viewLabel(file)}</span>
          </div>
          {hitView && (
            <div className="hit-stage">
              <div className="hit-where mono">
                {/^\d+$/.test(hits[hitIndex].label) ? `Seite ${hits[hitIndex].label}` : hits[hitIndex].label} · Treffer {hitIndex + 1} von {hits.length}
              </div>
              <HitExcerpt className="large" docId={file.id} pageNo={hits[hitIndex].no} words={terms} />
              <div className="hit-steps">
                <button type="button" className="btn-outline" onClick={() => step(-1)} disabled={hits.length < 2}>← Vorheriger</button>
                <button type="button" className="btn-outline" onClick={() => step(1)} disabled={hits.length < 2}>Nächster Treffer →</button>
                <button type="button" className="bar-link" onClick={() => {
                  setViewMatches({ current: 0, total: 0 });
                  setView('ganz');
                }}>Ganze Seite ansehen</button>
              </div>
            </div>
          )}
          {kind === 'pdf' && !hitView && (
            <PdfViewer ref={viewer} url={previewUrl(file.id)} initialPage={hits[hitIndex]?.no ?? startPage} initialTerms={terms}
              onPage={(no, of) => setPage({ no, of })} onMatches={(current, total) => setViewMatches({ current, total })}
              onOutline={setOutline} onScale={setScale} />
          )}
          {kind === 'image' && (
            <div className={`photo-stage${zoom === 1 ? ' fit' : ''}`}>
              <img src={previewUrl(file.id)} alt={file.title || file.name} style={zoom === 1 ? undefined : { width: `${zoom * 100}%` }}
                title={zoom === 1 ? 'Klick: vergrössern' : 'Klick: einpassen'} onClick={() => setZoom((z) => (z === 1 ? 2 : 1))} />
            </div>
          )}
          {kind === 'video' && (
            <div className="photo-stage fit">
              {/* Office videos have no subtitles, so no <track>. */}
              <video src={previewUrl(file.id)} controls preload="metadata" playsInline aria-label={file.title || file.name} />
            </div>
          )}
          {is3d && (
            <IfcViewer ref={model} url={previewUrl(file.id)} initialTerms={terms} onSelect={setElement}
              onMatches={(current, total) => setViewMatches({ current, total })} />
          )}
          {kind === 'drawing' && (
            <div className="image-stage drawing-stage">
              <img src={previewUrl(file.id)} alt={`Plan: ${file.title || file.name}`} style={{ width: `${zoom * 100}%`, maxWidth: 'none' }} />
            </div>
          )}
          {kind === 'text' && !hitView && (
            <TextPages id={file.id} name={file.name} terms={terms} current={page.no}
              onCount={(of) => setPage((p) => ({ ...p, of }))} />
          )}
        </section>

        <aside className="file-info" aria-label="Dateidetails">
          {file.tags && <FileTags fileId={file.id} tags={file.tags} />}
          <FileFacts file={file} hits={result ? result.matches : undefined} />
          <div className="info-block">
            <div className="info-path">
              <PathCrumbs sourceId={file.source?.id} sourceName={file.source?.name} path={file.path} fileId={file.id} q={q} />
            </div>
          </div>
          <div className="info-actions">
            <a href={downloadUrl(file.id)}>Herunterladen</a>
            {kind === 'pdf' && file.preview.source === 'converted' && <a href={previewUrl(file.id)} target="_blank" rel="noreferrer">PDF-Vorschau öffnen</a>}
          </div>
          {is3d && (
            <div className="info-card">
              <div className="file-label">Ausgewähltes Element</div>
              {element ? <ElementInfo info={element} /> : <div className="muted">Klick auf ein Bauteil oder einen Raum im Modell.</div>}
            </div>
          )}
          {file.status !== 'indexed' && (
            <div className="info-warn">
              <b>{file.status === 'error' ? 'Nicht lesbar:' : file.status === 'skipped' ? 'Nicht gelesen:' : 'Noch nicht gelesen.'}</b> {file.note ?? ''}
            </div>
          )}
          {file.project && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div className="file-label">Erkannte Bezüge</div>
              <div className="refs">
                <Link className="ref-project" to={`/projekte/${file.project.id}`}>{file.project.number} {file.project.name}</Link>
                {file.source && <span className="ref-plain">{file.source.name}</span>}
              </div>
            </div>
          )}
          {answers.length > 0 && (
            <section className="info-answers" aria-label="KI-Antworten mit dieser Datei">
              <div className="file-label">KI-Antworten mit dieser Datei</div>
              <AnswerLinks key={id} answers={answers} />
            </section>
          )}
          <div className="info-note">
            Recherchehilfe, keine Prüfung.
          </div>
        </aside>
      </div>
    </div>
  );
}

function ElementInfo({ info }: { info: IfcElementInfo }) {
  return (
    <div className="element">
      <div className="element-name">{info.longName || info.name || 'Ohne Namen'}</div>
      <div className="element-type mono">{info.type}{info.name && info.longName ? ` · ${info.name}` : ''}</div>
      {info.sets.map((s) => (
        <div key={s.name} className="element-set">
          <div className="file-label">{s.name}</div>
          <dl>
            {s.props.map((p) => (
              <div key={p.name}>
                <dt>{p.name}</dt>
                <dd>{p.value}</dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
      {info.sets.length === 0 && <div className="muted">Keine Eigenschaften hinterlegt.</div>}
    </div>
  );
}

/** Why the search in the file is not offered yet, by reading status (German, for the office). */
export function notSearchable(f: FileDetails): { title: string; text: string } {
  if (f.status === 'error') return { title: 'Nicht durchsuchbar.', text: f.note ?? 'Die Datei ist nicht lesbar.' };
  if (f.status === 'skipped') return { title: 'Nicht durchsuchbar.', text: f.note ?? 'Dieser Dateityp wird nicht gelesen.' };
  if (f.status !== 'indexed') return { title: 'Im Text noch nicht durchsucht.', text: 'Die Datei wird noch gelesen.' };
  return { title: 'Kein Text gefunden.', text: 'Die Datei hat keinen lesbaren Text.' };
}

function viewLabel(f: FileDetails): string {
  if (f.preview.kind === 'pdf') return f.preview.source === 'converted' ? `PDF-Vorschau aus ${f.ext.toUpperCase()}` : 'Original-PDF';
  if (f.preview.kind === 'model') return 'IFC-Modell';
  if (f.preview.kind === 'drawing') return 'DXF-Plan';
  if (f.preview.kind === 'image') return 'Bild';
  if (f.preview.kind === 'video') return 'Video';
  return 'Gelesener Text';
}


