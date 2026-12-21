/**
 * The results list: norms from the register and files, by relevance. A norm sits above the first file that scores
 * lower than it; without scores (older server) norms come first. Number, document, project and phase,
 * where in the file, date.
 */
import { documentFileUrl, type NormCard, type SearchHit } from '../../api';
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

/** Norms and files in one list, by score. Files keep their order (the server's), norms slot in between. */
export function mixByScore(norms: NormCard[], hits: SearchHit[]): ({ norm: NormCard } | { hit: SearchHit; index: number })[] {
  const rows: ({ norm: NormCard } | { hit: SearchHit; index: number })[] = [];
  const left = [...norms];
  hits.forEach((hit, index) => {
    while (left.length && (left[0].score === undefined || hit.score === undefined || left[0].score >= hit.score)) {
      rows.push({ norm: left.shift()! });
    }
    rows.push({ hit, index });
  });
  left.forEach((norm) => rows.push({ norm }));
  return rows;
}

export function ResultsTable({ hits, norms = [], offset, selectedId, onSelect }: {
  hits: SearchHit[];
  /** Norms from the register that match the query. Register only: never norm text. */
  norms?: NormCard[];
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
        {mixByScore(norms, hits).map((row) => {
          if ('norm' in row) return <NormRow key={row.norm.id} norm={row.norm} />;
          const { hit: h, index: i } = row;
          return (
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
          );
        })}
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

/** A norm from the register as a row in the list: number, edition, status, the office's note and the viewer link. */
export function NormRow({ norm }: { norm: NormCard }) {
  return (
    <tr className="norm-row" aria-label={`${norm.code}, Ausgabe ${norm.edition ?? 'unbekannt'}`}>
      <td className="cell-mono" style={{ color: 'var(--d-faint)' }}>Norm</td>
      <td>
        <div className="doc-name">
          <span className="norm-code">{norm.code}</span> {norm.title}
          <span className="tag" style={{ marginLeft: 6 }}>Nur Verweis</span>
        </div>
        {norm.office_note && <div className="snippet">{norm.office_note}</div>}
        {!norm.verified && (
          <div style={{ marginTop: 3, fontSize: 12, color: '#8a5700' }}>Ausgabe ungeprüft: noch nicht mit dem Katalog des Herausgebers verglichen.</div>
        )}
      </td>
      <td>
        <div>Normenregister</div>
        <div style={{ fontSize: 12, color: 'var(--d-faint)' }}>{norm.publisher ?? ''}</div>
      </td>
      <td className="cell-mono">{norm.edition ? `Ausgabe ${norm.edition}` : '–'}</td>
      <td style={{ fontSize: 12, color: norm.status === 'gültig' ? undefined : '#8a5700', fontWeight: norm.status === 'gültig' ? 400 : 600 }}>
        {norm.status}
      </td>
      <td style={{ paddingTop: 13 }}>
        {norm.viewer_url ? (
          <a className="open-button" href={norm.viewer_url} target="_blank" rel="noreferrer">
            {norm.publisher === 'SIA' ? 'SIA-Viewer' : 'Volltext'}
          </a>
        ) : null}
      </td>
    </tr>
  );
}
