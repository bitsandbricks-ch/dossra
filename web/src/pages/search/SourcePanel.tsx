/** One source of the AI answer in the side panel (board "Idee 23", 6): the text with exactly the quoted words marked. */
import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { fileHref } from '../files/api';
import { folderHref, folderOf } from '../files/folders';
import { fullTitle, markedParts, standOf, type AnswerSource } from './ai';

export function SourcePanel({ sources, n, query, onOpen, onClose }: {
  sources: AnswerSource[];
  n: number;
  /** The search words, marked in the file when it is opened. */
  query: string;
  onOpen: (n: number) => void;
  onClose: () => void;
}) {
  const x = sources[n - 1];
  const page = useRef<HTMLDivElement>(null);
  // A long page: scroll its own box (not the window) to the first quote.
  useEffect(() => {
    const mark = page.current?.querySelector('mark');
    if (page.current && mark) page.current.scrollTop = Math.max(0, mark.offsetTop - page.current.offsetTop - 60);
  }, [x]);
  if (!x) return null;
  return (
    <section className="panel fade" aria-label={`Quelle ${n}`}>
      <div className="panel-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="panel-title">{fullTitle(x)}</div>
          <div className="panel-meta">{[standOf(x), x.ext.toUpperCase(), x.page, x.project].filter(Boolean).join(' · ')}</div>
        </div>
        <button type="button" onClick={onClose} className="panel-close" aria-label="Quelle schliessen">×</button>
      </div>
      <div className="panel-body">
        <div className="panel-hits">
          <span style={{ color: 'var(--d-muted)' }}>Quelle</span>
          <b className="mono">{n} / {sources.length}</b>
          <span style={{ flex: 1 }} />
          <button type="button" className="quiet-button" disabled={n <= 1} onClick={() => onOpen(n - 1)}>Zurück</button>
          <button type="button" className="outline-button" disabled={n >= sources.length} onClick={() => onOpen(n + 1)}>Weiter</button>
        </div>
        <div className="panel-stage">
          <div className="panel-page answer-page" ref={page} tabIndex={0} role="region" aria-label="Textstelle">
            {markedParts(x.text, x.marks).map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>))}
          </div>
        </div>
        <div className="panel-note">
          {x.changed ? 'Diese Quelle wurde seither geändert. Ein zitierter Satz steht nicht mehr so darin.' : x.marks.length > 0 ? 'Markiert sind genau die Worte, auf die sich die Antwort stützt.' : 'Hier kommen die Wörter aus deiner Frage vor.'}
        </div>
        <div className="panel-actions">
          {x.document_id ? (
            <Link className="primary-button" style={{ flex: 1 }} to={fileHref(x.document_id, query, x.page_no)}>
              {x.page.startsWith('S. ') ? `Datei auf Seite ${x.page.slice(3)} öffnen` : 'Datei öffnen'}
            </Link>
          ) : x.link ? (
            <a className="primary-button" style={{ flex: 1 }} href={x.link} target="_blank" rel="noreferrer">Original öffnen</a>
          ) : (
            <Link className="primary-button" style={{ flex: 1 }} to={`/normen/${x.id}`}>Eintrag öffnen</Link>
          )}
          {x.document_id && x.source_id && x.path && (
            <Link className="outline-button" to={folderHref(x.source_id, folderOf(x.path), { datei: x.document_id, q: query })}>
              Im Ordner anzeigen
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}
