/**
 * The entry's full text on its details page (/normen/:id), inline:
 * - "Dokument": the PDF itself in the pdf.js viewer of the file page: the office's uploaded copy, the kept copy of a
 *   public link (VKF), or the linked NAS file (through the file preview, so NAS permissions apply);
 * - "Text": the text Dossra holds in its index, page by page, with page labels to cite.
 * Paid standards only ever have the office's own copy here (docs/grundlagen.md).
 */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import { PdfViewer } from '../files/PdfViewer';
import '../files/files.css';
import { entryPages, type EntryPages, type GrundlageDetail } from './api';

const PAGE_SIZE = 20;

export function FullText({ g }: { g: GrundlageDetail }) {
  const docUrl = g.document_url ?? (g.file_id ? `/api/files/${g.file_id}/preview` : null);
  const hasText = g.text === 'index' && g.text_pages > 0;
  const [view, setView] = useState<'dokument' | 'text'>(docUrl ? 'dokument' : 'text');
  const [page, setPage] = useState<{ no: number; of: number } | null>(null);

  return (
    <section className="card gl-fulltext">
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <span className="label" style={{ marginRight: 'auto' }}>Volltext</span>
        {view === 'dokument' && page && <span className="gl-where">Seite {page.no} von {page.of}</span>}
        <div className="gl-tabs" role="tablist" aria-label="Ansicht">
          {docUrl && (
            <button type="button" role="tab" aria-selected={view === 'dokument'} onClick={() => setView('dokument')}>Dokument</button>
          )}
          {hasText && (
            <button type="button" role="tab" aria-selected={view === 'text'} onClick={() => setView('text')}>Text</button>
          )}
        </div>
      </div>
      {view === 'dokument' && docUrl ? (
        <div className="gl-doc">
          <PdfViewer url={docUrl} onPage={(no, of) => setPage({ no, of })} />
        </div>
      ) : (
        <TextList id={g.id} code={g.code} />
      )}
      <div style={{ color: 'var(--d-faint)', fontSize: 12 }}>
        Zitieren mit Nummer, Ausgabe und Seite. Massgebend ist die Norm selbst; Hilfe zur Recherche, keine Prüfung.
      </div>
    </section>
  );
}

function TextList({ id, code }: { id: string; code: string }) {
  const [data, setData] = useState<EntryPages | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    entryPages(id, 1, PAGE_SIZE).then((r) => live && setData(r), (e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [id]);

  async function more() {
    if (!data) return;
    setBusy(true);
    try {
      const next = await entryPages(id, data.pages.length + 1, PAGE_SIZE);
      setData({ ...next, pages: [...data.pages, ...next.pages] });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }

  if (error) return <div role="alert" className="gl-error">{error}</div>;
  if (!data) return <div aria-busy="true" className="gl-text" />;
  if (data.total === 0) {
    return <div className="gl-empty">Nicht gefunden: kein Text, den du sehen darfst{data.hidden ? ` (${data.hidden} Seiten aus Dateien ohne Zugriff)` : ''}.</div>;
  }
  return (
    <div className="gl-text">
      {data.pages.map((p) => (
        <article key={p.no} className="gl-text-page" aria-label={`${code}:${data.edition}, ${p.label}`}>
          <div className="gl-text-label">
            {p.file_id ? <Link to={`/dateien/${p.file_id}`}>{p.label}</Link> : p.label}
          </div>
          <div className="gl-text-body">{p.text}</div>
        </article>
      ))}
      {data.pages.length < data.total && (
        <button type="button" className="gl-soft" disabled={busy} onClick={() => void more()}>
          Weitere Seiten ({data.total - data.pages.length})
        </button>
      )}
      {data.hidden > 0 && <div className="gl-where">{data.hidden} Seiten aus Dateien, die du nicht öffnen darfst, sind ausgeblendet.</div>}
    </div>
  );
}
