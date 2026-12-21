/**
 * The results list: norms from the register and files, by relevance. A norm sits above the first file that scores
 * lower than it; without scores (older server) norms come first. Number, document, project and phase,
 * where in the file, date.
 */
import { Fragment } from 'react';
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

/** At most this many norm rows above the first file, so files stay in view. */
export const MAX_LEADING_NORMS = 2;

type Row = { norm: NormCard } | { hit: SearchHit; index: number };

/**
 * Norms and files in one list, by score. Files keep their order (the server's), norms slot in between. With files
 * in the list, at most MAX_LEADING_NORMS norms come before the first one; the rest are returned as `hidden`.
 */
export function mixByScore(norms: NormCard[], hits: SearchHit[]): { rows: Row[]; hidden: number } {
  const rows: Row[] = [];
  const left = [...norms];
  let hidden = 0;
  hits.forEach((hit, index) => {
    while (left.length && (left[0].score === undefined || hit.score === undefined || left[0].score >= hit.score)) {
      const norm = left.shift()!;
      if (index === 0 && rows.length >= MAX_LEADING_NORMS) hidden += 1;
      else rows.push({ norm });
    }
    rows.push({ hit, index });
  });
  left.forEach((norm) => rows.push({ norm }));
  return { rows, hidden };
}

/** "Lignum-Dokumentation Brandschutz (Holzbau)" under code "Lignum-Dokumentation Brandschutz" -> "(Holzbau)". */
export function titleAfterCode(code: string, title: string): string {
  return title.toLowerCase().startsWith(code.toLowerCase()) ? title.slice(code.length).trim() : title;
}

export function ResultsTable({ hits, norms = [], offset, selectedId, onSelect, onMoreNorms }: {
  hits: SearchHit[];
  /** Norms from the register that match the query. Register only: never norm text. */
  norms?: NormCard[];
  offset: number;
  selectedId: string | null;
  onSelect: (hit: SearchHit) => void;
  /** Show all norms (the Normen filter "Nur Normen"); offered when norms were left out to keep files in view. */
  onMoreNorms?: () => void;
}) {
  const { rows, hidden } = mixByScore(norms, hits);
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
        {rows.map((row) => {
          if ('norm' in row) return <NormRow key={row.norm.id} norm={row.norm} />;
          const { hit: h, index: i } = row;
          return (
            <Fragment key={h.id}>
            {i === 0 && hidden > 0 && (
              <tr className="norm-more">
                <td colSpan={6}>
                  <button type="button" className="filter-reset" onClick={onMoreNorms}>
                    {hidden === 1 ? 'Eine weitere Norm' : `${hidden} weitere Normen`} im Register
                  </button>
                </td>
              </tr>
            )}
            <tr className={h.id === selectedId ? 'selected' : undefined} onClick={() => onSelect(h)}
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
                  {h.text_searched === false && (
                    <span className="tag" title={h.text_note ?? undefined}>Nur Name durchsucht</span>
                  )}
                </div>
                {h.text_searched === false && h.text_note && (
                  <div style={{ marginTop: 3, fontSize: 12, color: 'var(--d-muted)' }}>{h.text_note}</div>
                )}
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
            </Fragment>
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
          <span className="norm-code">{norm.code}</span> {titleAfterCode(norm.code, norm.title)}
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
            {/* Register only: the link opens the publisher's page, not text indexed here. */}
            {norm.publisher === 'SIA' ? 'SIA-Viewer' : 'Beim Herausgeber'}
          </a>
        ) : null}
      </td>
    </tr>
  );
}
