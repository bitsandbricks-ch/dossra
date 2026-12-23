/**
 * Search inside one project: the normal search (/api/search) with the project as scope. Finds files
 * in the project's linked folders that the person may see on the NAS, and matching norm entries.
 */
import { useEffect, useState } from 'react';
import { finderHref } from '../files/openOnNas';
import { ApiError, documentFileUrl, search, type SearchResult } from '../../api';
import { formatDate, formatNumber, snippetParts } from '../../format';

export function ProjectSearch({ projectId, projectNumber }: { projectId: string; projectNumber: string }) {
  const [q, setQ] = useState('');
  const [result, setResult] = useState<SearchResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!q.trim()) {
      setResult(null);
      return;
    }
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      search({ q, projekt: [projectId], limit: 20 }, ctrl.signal).then(
        (r) => (setResult(r), setError(null)),
        (e) => {
          if (ctrl.signal.aborted) return;
          setError(e instanceof ApiError ? e.message : 'Die Suche ging nicht.');
        },
      );
    }, 250);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [q, projectId]);

  return (
    <section className="card pj-card">
      <span className="label">Suche in Projekt {projectNumber}</span>
      <input className="search-input" style={{ fontSize: 22 }} value={q} placeholder="z. B. Brandschutz Treppenhaus"
        aria-label="Im Projekt suchen" onChange={(e) => setQ(e.currentTarget.value)} />
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {result?.error && <div className="warn-note">{result.error}</div>}
      {result && !result.error && (
        <div className="search-meta">
          <span>
            <b>{formatNumber(result.documents)}</b> {result.documents === 1 ? 'Dokument' : 'Dokumente'}
          </span>
          <span className="cell-mono">{result.took_ms} ms</span>
        </div>
      )}
      {result && !result.error && result.hits.length === 0 && result.norms.length === 0 && (
        <div className="notice">
          <span className="label">Nicht gefunden</span>
          <div>Im Projekt passt keine Datei, die du sehen darfst, zu «{result.query}».</div>
        </div>
      )}
      {result && result.norms.length > 0 && (
        <div style={{ fontSize: 13 }}>
          <span className="label">Normen im Register</span>{' '}
          {result.norms.map((n) => (
            <span key={n.id} className="norm-code" style={{ fontSize: 13, marginRight: 10 }}>
              {n.code}:{n.edition}
            </span>
          ))}
        </div>
      )}
      {result && result.hits.length > 0 && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr>
                <th>Dokument</th>
                <th>Seite</th>
                <th>Geändert</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {result.hits.map((h) => (
                <tr key={h.id} style={{ cursor: 'default' }}>
                  <td>
                    <span className="doc-name">{h.title || h.name}</span>
                    <span className="ext">{h.ext}</span>
                    <div className="snippet">
                      {snippetParts(h.snippet).map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>))}
                    </div>
                    <div className="path">{h.path}</div>
                  </td>
                  <td className="cell-mono">{h.page ? `S. ${h.page}` : ''}</td>
                  <td className="cell-mono">{formatDate(h.modified)}</td>
                  <td>
                    <a className="open-button" href={finderHref(h.open_url) ?? documentFileUrl(h.id)} target="_blank" rel="noreferrer">
                      Öffnen
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
