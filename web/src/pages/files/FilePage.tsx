/**
 * The file details page, /dateien/<id>?q=<words>&seite=<page>. Built to the mock "Dateiansicht mit Viewer".
 *
 * Left: search inside the file. The server searches the text Dossra read (OCR for scans), so the list of pages
 * with hits also works for scans; pdf.js marks the same words in the page and steps through them.
 * Middle: the viewer. PDFs and converted Word/Excel/PowerPoint files in pdf.js, images as they are, everything else
 * as the extracted text page by page. Right: the title block with type, size, dates, project, text layer and path.
 *
 * The search page opens this page with the search words and the page of the best hit (fileHref in api.ts).
 */
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { formatBytes, formatDate, snippetParts } from '../../format';
import { downloadUrl, fileDetails, previewUrl, searchInFile, type FileDetails, type FileSearchResult } from './api';
import { PdfViewer, type OutlineItem, type PdfViewerHandle } from './PdfViewer';
import { TextPages } from './TextPages';
import './files.css';

export function FilePage() {
  const { id = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const startPage = Number(params.get('seite')) || null;

  const [file, setFile] = useState<FileDetails | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState(q);
  const [result, setResult] = useState<FileSearchResult | null>(null);
  const [page, setPage] = useState<{ no: number; of: number }>({ no: startPage ?? 1, of: 0 });
  const [pdfMatches, setPdfMatches] = useState({ current: 0, total: 0 });
  const [hitIndex, setHitIndex] = useState(0); // used when pdf.js finds nothing (scans) or there is no PDF
  const [outline, setOutline] = useState<OutlineItem[]>([]);
  const [scale, setScale] = useState(100);
  const [copied, setCopied] = useState(false);
  const viewer = useRef<PdfViewerHandle>(null);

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
    setDraft(q);
    setHitIndex(0);
    if (!q.trim()) {
      setResult(null);
      viewer.current?.find([]);
      return;
    }
    const ctrl = new AbortController();
    searchInFile(id, q, ctrl.signal).then(
      (r) => {
        setResult(r);
        viewer.current?.find(r.terms);
      },
      () => setResult(null),
    );
    return () => ctrl.abort();
  }, [id, q]);

  const kind = file?.preview.kind;
  const usePdfFind = kind === 'pdf' && pdfMatches.total > 0;
  const hits = result?.pages ?? [];
  const terms = useMemo(() => result?.terms ?? [], [result]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const next = new URLSearchParams(params);
    if (draft.trim()) next.set('q', draft.trim());
    else next.delete('q');
    next.delete('seite');
    setParams(next, { replace: true });
  };

  const goToPage = (no: number) => {
    if (kind === 'pdf') viewer.current?.goToPage(no);
    setPage((p) => ({ ...p, no }));
  };

  const step = (dir: 1 | -1) => {
    if (usePdfFind) {
      if (dir > 0) viewer.current?.next();
      else viewer.current?.previous();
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
    if (kind === 'pdf' && file?.preview.source === 'converted' && usePdfFind) viewer.current?.next();
    else goToPage(hits[i].no);
  };

  const copyPath = async () => {
    if (!file) return;
    try {
      await navigator.clipboard.writeText(file.open_url ?? file.path);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  if (error) {
    return (
      <div className="notice">
        <span className="label">Datei</span>
        <div>{error}</div>
        <Link to={q ? `/?q=${encodeURIComponent(q)}` : '/'}>Zurück zur Suche</Link>
      </div>
    );
  }
  if (!file) return <div className="notice">Datei wird geladen …</div>;

  const crumbs = [file.project ? `${file.project.number} ${file.project.name}` : file.source?.name, ...file.folder.split('/').slice(-1)]
    .filter(Boolean).join(' › ');
  const counter = usePdfFind
    ? `${pdfMatches.current} / ${pdfMatches.total} Stellen`
    : result ? `${hits.length ? hitIndex + 1 : 0} / ${hits.length} ${hits.length === 1 ? 'Seite' : 'Seiten'}` : '';
  const currentHitPage = usePdfFind ? page.no : hits[hitIndex]?.no;

  return (
    <div className="file-page fade">
      <header className="file-head">
        <Link className="back" to={q ? `/?q=${encodeURIComponent(q)}` : '/'}>← {q ? 'Zurück zu den Treffern' : 'Zur Suche'}</Link>
        <span className="sep" aria-hidden="true">|</span>
        {crumbs && <div className="crumbs">{crumbs} ›</div>}
        <h1 title={file.name}>{file.name}</h1>
        <div className="grow" />
        <button type="button" className="btn-outline" onClick={copyPath}>{copied ? 'Kopiert' : 'Pfad kopieren'}</button>
        {file.open_url && <a className="btn-solid" href={file.open_url}>Im Finder öffnen</a>}
      </header>

      <div className="file-cols">
        <aside className="file-search" aria-label="In der Datei suchen">
          <div className="file-label">In der Datei suchen</div>
          <form role="search" onSubmit={submit}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-4-4" />
            </svg>
            <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Wort in der Datei" aria-label="Wort in der Datei" />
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

        <section className="file-view" aria-label="Vorschau">
          <div className="view-bar">
            {page.of > 0 && (
              <span>Seite <b>{page.no}</b> / {page.of}</span>
            )}
            {kind === 'pdf' && (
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
            <span className="grow" />
            <span className="kind">{viewLabel(file)}</span>
          </div>
          {kind === 'pdf' && (
            <PdfViewer ref={viewer} url={previewUrl(file.id)} initialPage={startPage} initialTerms={terms}
              onPage={(no, of) => setPage({ no, of })} onMatches={(current, total) => setPdfMatches({ current, total })}
              onOutline={setOutline} onScale={setScale} />
          )}
          {kind === 'image' && (
            <div className="image-stage">
              <img src={previewUrl(file.id)} alt={file.title || file.name} />
            </div>
          )}
          {kind === 'text' && (
            <TextPages id={file.id} name={file.name} terms={terms} current={page.no}
              onCount={(of) => setPage((p) => ({ ...p, of }))} />
          )}
        </section>

        <aside className="file-info" aria-label="Dateidetails">
          <div className="info-block">
            <div className="info-grid">
              <div><div className="file-label">Typ</div><div className="v mono">{file.ext.toUpperCase() || '–'}{file.page_count ? ` · ${file.page_count} ${file.page_count === 1 ? 'Seite' : 'Seiten'}` : ''}</div></div>
              <div><div className="file-label">Grösse</div><div className="v mono">{formatBytes(file.size)}</div></div>
              <div><div className="file-label">Geändert</div><div className="v mono">{formatDate(file.modified)}</div></div>
              <div><div className="file-label">Gelesen</div><div className="v mono">{formatDate(file.indexed_at) || '–'}</div></div>
              <div><div className="file-label">Phase</div><div className="v">{file.project?.phase || '–'}</div></div>
              <div><div className="file-label">Textebene</div><div className="v">{textLayer(file)}</div></div>
            </div>
            <div className="info-path">{file.source ? `${file.source.name}/` : ''}{file.path}</div>
          </div>
          <div className="info-actions">
            <a href={downloadUrl(file.id)}>Herunterladen</a>
            {kind === 'pdf' && file.preview.source === 'converted' && <a href={previewUrl(file.id)} target="_blank" rel="noreferrer">PDF-Vorschau öffnen</a>}
          </div>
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
          <div className="info-note">
            Word, Excel und PowerPoint öffnen in derselben Ansicht als PDF-Vorschau. Scans haben eine Textebene aus der
            Texterkennung. Dossra ist eine Recherchehilfe, keine Prüfung.
          </div>
        </aside>
      </div>
    </div>
  );
}

function viewLabel(f: FileDetails): string {
  if (f.preview.kind === 'pdf') return f.preview.source === 'converted' ? `PDF-Vorschau aus ${f.ext.toUpperCase()}` : 'Original-PDF';
  if (f.preview.kind === 'image') return 'Bild';
  return 'Gelesener Text';
}

function textLayer(f: FileDetails): string {
  if (f.status !== 'indexed') return 'Noch keine';
  if (f.ocr) return 'Texterkennung';
  return 'Original';
}
