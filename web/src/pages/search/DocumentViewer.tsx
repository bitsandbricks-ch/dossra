/**
 * The side panel for a selected result (board "Karten", 5): title and facts, the text of one page on a white sheet
 * with the search words marked, the pages with matches, open / Finder / copy path, and an info grid. The text is what Dossra read from the file (with OCR
 * for scans), so it can differ from the original layout: the "open" button shows the real file.
 * The sheet is an excerpt as in the mock: no scroll bar of its own, it starts at the first match and fades out where the
 * page goes on. The whole page is one click away ("Datei öffnen").
 */
import { Loader } from '@mantine/core';
import { Link } from 'react-router-dom';
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ApiError, documentInfo, documentPage, type DocumentInfo, type DocumentPageText, type SearchHit } from '../../api';
import { formatBytes, formatDate, markWords, queryWords } from '../../format';
import { fileHref, previewUrl } from '../files/api';
import { folderHref, folderOf } from '../files/folders';
import { PathCrumbs } from '../files/PathCrumbs';
import { finderHref, nasCopyText } from '../files/openOnNas';
import { Parts } from './Parts';

// The 3D viewer (web-ifc + three.js) is large: loaded only when an IFC file is previewed.
const IfcViewer = lazy(() => import('../files/IfcViewer').then((m) => ({ default: m.IfcViewer })));

/** Endings the browser shows itself (as on the file page, backend modules/files.py IMAGE_EXTS and VIDEO_MIME). */
const IMAGE_EXT = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'svg'];
const VIDEO_EXT = ['mp4', 'm4v', 'mov', 'webm'];

/** "image", "video" or "model" (IFC in 3D) when the side panel shows the file itself instead of its text. */
export function mediaKind(ext: string): 'image' | 'video' | 'model' | null {
  const e = ext.toLowerCase();
  return IMAGE_EXT.includes(e) ? 'image' : VIDEO_EXT.includes(e) ? 'video' : e === 'ifc' ? 'model' : null;
}

/** The page number to show first: the best match's page, else the first page. */
export function startPage(info: DocumentInfo, hit: SearchHit | null): number | null {
  if (info.pages.length === 0) return null;
  if (hit?.page) {
    const match = info.pages.find((p) => (p.label ?? String(p.no)) === hit.page);
    if (match) return match.no;
  }
  return info.pages[0].no;
}

export function DocumentViewer({ id, hit, query, page, onPage, onClose }: {
  id: string;
  hit: SearchHit | null;
  query: string;
  page: number | null;
  onPage: (no: number) => void;
  onClose: () => void;
}) {
  const [info, setInfo] = useState<DocumentInfo | null>(null);
  const [text, setText] = useState<DocumentPageText | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const [cut, setCut] = useState({ top: false, bottom: false });

  useEffect(() => {
    let alive = true;
    setInfo(null);
    setError(null);
    documentInfo(id).then(
      (d) => alive && setInfo(d),
      (e) => alive && setError(e instanceof ApiError && e.status === 404 ? 'Diese Datei ist für dein Konto auf dem NAS gesperrt oder nicht mehr da.' : 'Die Datei konnte nicht geladen werden.'),
    );
    return () => {
      alive = false;
    };
  }, [id]);

  const media = info ? mediaKind(info.ext) : null;
  const sourceId = info?.source?.id ?? hit?.source_id ?? null;
  // Images and videos show themselves, not their text (EXIF, OCR): no page to load.
  const current = info && !media ? (page ?? startPage(info, hit)) : null;

  useEffect(() => {
    if (current === null) return;
    let alive = true;
    setText(null);
    documentPage(id, current).then(
      (t) => alive && setText(t),
      () => alive && setText({ no: current, label: null, text: '' }),
    );
    return () => {
      alive = false;
    };
  }, [id, current]);

  // Show the excerpt around the first match, and fade the edges where text is cut off.
  useLayoutEffect(() => {
    const el = sheet.current;
    if (!el) return;
    const mark = el.querySelector('mark');
    el.scrollTop = mark ? Math.max(0, mark.offsetTop - 48) : 0;
    setCut({ top: el.scrollTop > 0, bottom: el.scrollTop + el.clientHeight < el.scrollHeight - 1 });
  }, [text]);

  const hitLabels = [...new Set([hit?.page, ...(hit?.pages ?? [])].filter(Boolean) as string[])];
  const words = queryWords(query);
  const [said, setSaid] = useState('');
  const labelOf = (p: { no: number; label: string | null }) => p.label ?? String(p.no);
  // The page pills: pages with matches; without any (a file found by name), all pages up to a dozen.
  const pills = info && !media
    ? (hitLabels.length ? info.pages.filter((p) => hitLabels.includes(labelOf(p))) : info.pages.slice(0, 12))
    : [];
  const at = pills.findIndex((p) => p.no === current);
  const project = hit?.project ?? null;

  return (
    <section className="panel fade" aria-label="Vorschau">
      <div className="panel-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="panel-title">{info ? info.title || info.name : hit ? hit.title || hit.name : 'Datei'}</div>
          {info && (
            <div className="panel-meta">
              {info.ext.toUpperCase()}
              {!media && info.pages.length > 0 && ` · ${info.pages.length} ${info.pages.length === 1 ? 'Seite' : 'Seiten'}`}
              {` · geändert ${formatDate(info.modified)} · ${formatBytes(info.size)}`}
            </div>
          )}
        </div>
        <button type="button" onClick={onClose} className="panel-close" aria-label="Vorschau schliessen">×</button>
      </div>
      {error && <div className="panel-body">{error}</div>}
      {!error && !info && (
        <div className="panel-body">
          <Loader size="xs" color="dark" aria-label="Lädt" />
        </div>
      )}
      {info && (
        <div className="panel-body">
          {info.status !== 'indexed' && (
            <div className="warn-note">
              <b>{info.status === 'error' ? 'Nicht lesbar:' : 'Noch nicht gelesen.'}</b> {info.note ?? ''}
            </div>
          )}
          {media && (
            <div className="panel-stage media">
              {media === 'image' ? (
                <img src={previewUrl(info.id)} alt={info.title || info.name} className="panel-media" />
              ) : media === 'model' ? (
                <Suspense fallback={<Loader size="xs" color="dark" aria-label="Lädt" />}>
                  <div className="panel-model"><IfcViewer url={previewUrl(info.id)} initialTerms={words} /></div>
                </Suspense>
              ) : (
                // Office videos have no subtitles, so no <track>.
                <video src={previewUrl(info.id)} controls preload="metadata" playsInline aria-label={info.title || info.name}
                  className="panel-media" />
              )}
            </div>
          )}
          {!media && info.pages.length > 0 && (
            <div className="panel-stage">
              <div ref={sheet} className={`panel-page${cut.top ? ' cut-top' : ''}${cut.bottom ? ' cut-bottom' : ''}`} aria-live="polite">
                {text === null ? (
                  <Loader size="xs" color="dark" aria-label="Lädt" />
                ) : text.text ? (
                  <Parts parts={markWords(text.text, words)} />
                ) : (
                  <span style={{ color: 'var(--d-faint)' }}>Auf dieser Seite wurde kein Text gefunden.</span>
                )}
              </div>
            </div>
          )}
          {pills.length > 0 && (
            <div className="panel-hits">
              <span style={{ color: 'var(--d-muted)' }}>{hitLabels.length ? 'Treffer in der Datei' : 'Seiten'}</span>
              {hitLabels.length > 0 && <b className="mono">{at >= 0 ? at + 1 : '–'} / {pills.length}</b>}
              <span style={{ flex: 1 }} />
              <div className="pages" role="list">
                {pills.map((p) => (
                  <button key={p.no} type="button" role="listitem" onClick={() => onPage(p.no)}
                    className={p.no === current ? 'page-pill current' : 'page-pill'} aria-current={p.no === current ? 'page' : undefined}>
                    {/^\d+$/.test(labelOf(p)) ? `S. ${labelOf(p)}` : labelOf(p)}
                  </button>
                ))}
              </div>
            </div>
          )}
          {info.ocr && <div className="panel-note">Text aus der Texterkennung, kann abweichen.</div>}
          <div className="panel-actions">
            <Link className="primary-button" style={{ flex: 1 }} to={fileHref(info.id, query, current)}>Datei öffnen</Link>
            {sourceId && (
              <Link className="outline-button" to={folderHref(sourceId, folderOf(info.path), { datei: info.id, q: query })}>
                Im Ordner anzeigen
              </Link>
            )}
            {finderHref(info.open_url) && <a className="outline-button" href={finderHref(info.open_url)!}>Im Finder</a>}
            <button type="button" className="quiet-button"
              onClick={() => void navigator.clipboard?.writeText(nasCopyText(info.open_url, info.path)).then(() => setSaid('Pfad kopiert'), () => setSaid('Kopieren nicht möglich'))}>
              Pfad kopieren
            </button>
          </div>
          <span className="bnb-sr-only" role="status">{said}</span>
          <div className="panel-grid">
            <div>
              <div className="label">Projekt</div>
              {project ? <><span className="pnr">{project.number}</span> {project.name}</> : '–'}
            </div>
            <div>
              <div className="label">Phase</div>
              {project?.phase ?? '–'}
            </div>
            <div>
              <div className="label">Quelle</div>
              {hit?.source ?? '–'}
            </div>
            <div>
              <div className="label">Gelesen</div>
              {info.status === 'indexed' ? (info.ocr ? 'mit OCR' : 'Text') : info.status === 'error' ? 'nicht lesbar' : 'noch nicht'}
            </div>
          </div>
          <div className="path" style={{ marginTop: 0 }}>
            <PathCrumbs sourceId={sourceId} sourceName={info.source?.name ?? hit?.source} path={info.path} fileId={info.id} q={query} />
          </div>
        </div>
      )}
    </section>
  );
}
