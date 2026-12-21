/**
 * A file's head as an info card and the text of one page, with the search words marked.
 * Pages with matches are outlined in Waldgrün. The text is what Dossra read from the file (with OCR
 * for scans), so it can differ from the original layout: the "open" button shows the real file.
 */
import { Loader } from '@mantine/core';
import { Link } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { ApiError, documentInfo, documentPage, type DocumentInfo, type DocumentPageText, type SearchHit } from '../../api';
import { formatBytes, formatDate, markWords, queryWords } from '../../format';
import { fileHref } from '../files/api';
import { Parts } from './Parts';
import { OpenButton } from './ResultsTable';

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

  const current = info ? (page ?? startPage(info, hit)) : null;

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

  const hitPages = new Set([hit?.page, ...(hit?.pages ?? [])].filter(Boolean) as string[]);
  const words = queryWords(query);

  return (
    <section className="schild fade" aria-label="Dokument">
      <div className="schild-head">
        <span className="label" style={{ fontSize: 10 }}>Dokument</span>
        <button type="button" onClick={onClose} className="chip-add" style={{ padding: '0 8px' }} aria-label="Dokument schliessen">
          Schliessen ×
        </button>
      </div>
      {error && <div className="schild-body">{error}</div>}
      {!error && !info && (
        <div className="schild-body">
          <Loader size="xs" color="dark" aria-label="Lädt" />
        </div>
      )}
      {info && (
        <>
          <div className="schild-grid">
            <div>
              <div className="label">Typ</div>
              <div className="value mono" style={{ textTransform: 'uppercase' }}>{info.ext}</div>
            </div>
            <div>
              <div className="label">Seiten</div>
              <div className="value mono">{info.pages.length || '–'}</div>
            </div>
            <div>
              <div className="label">Geändert</div>
              <div className="value mono">{formatDate(info.modified)}</div>
            </div>
            <div>
              <div className="label">Grösse</div>
              <div className="value mono">{formatBytes(info.size)}</div>
            </div>
          </div>
          <div className="schild-body">
            <div className="schild-title">{info.title || info.name}</div>
            <div className="path" style={{ marginTop: 0 }}>{info.path}</div>
            {info.ocr && <div style={{ color: 'var(--d-muted)' }}>Text per Texterkennung (OCR) gelesen.</div>}
            {info.status !== 'indexed' && (
              <div className="warn-note">
                <b>{info.status === 'error' ? 'Nicht lesbar:' : 'Noch nicht gelesen.'}</b> {info.note ?? ''}
              </div>
            )}
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <Link className="open-button" to={fileHref(info.id, query, current)}>Ansehen</Link>
              <OpenButton hit={info} />
            </div>
            {info.pages.length > 0 && (
              <>
                <div className="label" style={{ marginTop: 4 }}>Seiten</div>
                <div className="pages" role="list">
                  {info.pages.map((p) => {
                    const label = p.label ?? String(p.no);
                    const cls = 'page-button' + (p.no === current ? ' current' : hitPages.has(label) ? ' hit' : '');
                    return (
                      <button key={p.no} type="button" role="listitem" className={cls} onClick={() => onPage(p.no)}
                        aria-current={p.no === current ? 'page' : undefined} title={hitPages.has(label) ? 'Seite mit Treffer' : undefined}>
                        {label}
                      </button>
                    );
                  })}
                </div>
                <div className="page-text" aria-live="polite">
                  {text === null ? (
                    <Loader size="xs" color="dark" aria-label="Lädt" />
                  ) : text.text ? (
                    <Parts parts={markWords(text.text, words)} />
                  ) : (
                    <span style={{ color: 'var(--d-faint)' }}>Auf dieser Seite wurde kein Text gefunden.</span>
                  )}
                </div>
                <div style={{ fontSize: 12, color: 'var(--d-faint)' }}>
                  Quelle: {info.name}
                  {current !== null ? `, S. ${info.pages.find((p) => p.no === current)?.label ?? current}` : ''}
                </div>
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}
