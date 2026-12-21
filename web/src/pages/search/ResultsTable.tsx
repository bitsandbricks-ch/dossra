/** Planliste: the results as a ruled plan list. Number, document, project and phase, where in the file, date. */
import { documentFileUrl, type SearchHit } from '../../api';
import { formatDate, snippetParts, trimToHit } from '../../format';
import { Parts } from './Parts';

/** "S. 7", "S. 3 · OCR", or "OCR" for a file without page labels. */
export function whereLabel(hit: SearchHit): string {
  const parts: string[] = [];
  if (hit.page) parts.push(/^\d+$/.test(hit.page) ? `S. ${hit.page}` : hit.page);
  if (hit.pages.length > 1) parts.push(`+${hit.pages.length - 1}`);
  if (hit.ocr) parts.push('OCR');
  return parts.join(' · ');
}

export function ResultsTable({ hits, offset, selectedId, onSelect }: {
  hits: SearchHit[];
  offset: number;
  selectedId: string | null;
  onSelect: (hit: SearchHit) => void;
}) {
  return (
    <table className="planliste">
      <thead>
        <tr>
          <th style={{ width: 40 }}>Nr</th>
          <th>Dokument</th>
          <th>Projekt</th>
          <th>Fundstelle</th>
          <th>Datum</th>
          <th>
            <span className="bnb-sr-only">Öffnen</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {hits.map((h, i) => (
          <tr key={h.id} className={h.id === selectedId ? 'selected' : undefined} onClick={() => onSelect(h)}
            aria-selected={h.id === selectedId}>
            <td className="cell-mono" style={{ color: 'var(--d-faint)' }}>
              {String(offset + i + 1).padStart(2, '0')}
            </td>
            <td>
              <div className="doc-name">
                {/* A real button, so the row can be opened with the keyboard too. */}
                <button type="button" onClick={(e) => { e.stopPropagation(); onSelect(h); }}
                  style={{ all: 'unset', cursor: 'pointer' }}>
                  {h.title || h.name}
                </button>
                <span className="ext">{h.ext}</span>
              </div>
              {h.snippet && (
                <div className="snippet">
                  <Parts parts={trimToHit(snippetParts(h.snippet))} />
                </div>
              )}
              <div className="path">
                {h.source ? `${h.source}/` : ''}
                {h.path}
              </div>
            </td>
            <td>
              {h.project ? (
                <>
                  <div style={{ whiteSpace: 'nowrap' }}>
                    <span className="pnr">{h.project.number}</span> {h.project.name}
                  </div>
                  {h.project.phase && <div style={{ fontSize: 12, color: 'var(--d-faint)' }}>{h.project.phase}</div>}
                </>
              ) : (
                <span style={{ color: 'var(--d-faint)' }}>–</span>
              )}
            </td>
            <td className="cell-mono">{whereLabel(h)}</td>
            <td className="cell-mono">{formatDate(h.modified)}</td>
            <td style={{ paddingTop: 13 }} onClick={(e) => e.stopPropagation()}>
              <OpenButton hit={h} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** On a Mac with the NAS mounted, open the file in the Finder; otherwise download it through Dossra. */
export function OpenButton({ hit }: { hit: Pick<SearchHit, 'id' | 'open_url'> }) {
  if (hit.open_url) {
    return (
      <a className="open-button" href={hit.open_url}>
        Im Finder öffnen
      </a>
    );
  }
  return (
    <a className="open-button" href={documentFileUrl(hit.id)} target="_blank" rel="noreferrer">
      Datei öffnen
    </a>
  );
}
