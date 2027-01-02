/**
 * The results as a list ("Liste"; the cards are ResultCards.tsx): norms from the register and files, by relevance.
 * A norm sits above the first file that scores lower than it; without scores (older server) norms come first.
 * Number, document, project and phase, where in the file, date. Mouse and keyboard: useResultNav.tsx.
 */
import { Fragment, type HTMLAttributes, type Ref } from 'react';
import { finderHref } from '../files/openOnNas';
import { Link } from 'react-router-dom';
import { documentFileUrl, type NormCard, type ProjectHitCard, type SearchHit } from '../../api';
import { formatDate, snippetParts, trimToHit } from '../../format';
import { PathCrumbs } from '../files/PathCrumbs';
import { Copies } from './Copies';
import { Parts } from './Parts';
import { fileHref, stop, useResultNav, type Row } from './useResultNav';

export { fileHref, nasPath } from './useResultNav';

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

/** Where project cards go among the cards: after this many files (board "Karten": file, norm, file, project). */
export const PROJECTS_AFTER = 2;
/** At most this many project cards, so files stay in view; the Projekt filter lists all. */
export const MAX_PROJECT_CARDS = 2;

/** Norms and files by score (mixByScore), with the project cards after the first PROJECTS_AFTER files. */
export function mixRows(norms: NormCard[], hits: SearchHit[], projects: ProjectHitCard[]): { rows: Row[]; hidden: number } {
  const { rows, hidden } = mixByScore(norms, hits);
  if (!projects.length) return { rows, hidden };
  const at = rows.findIndex((r) => 'hit' in r && r.index === PROJECTS_AFTER - 1);
  const shown = hits.length || norms.length ? projects.slice(0, MAX_PROJECT_CARDS) : projects; // the tab Projekte: all
  const cut = at === -1 ? rows.length : at + 1;
  return { rows: [...rows.slice(0, cut), ...shown.map((project) => ({ project })), ...rows.slice(cut)], hidden };
}


/** "Lignum-Dokumentation Brandschutz (Holzbau)" under code "Lignum-Dokumentation Brandschutz" -> "Holzbau". */
export function titleAfterCode(code: string, title: string): string {
  if (!title.toLowerCase().startsWith(code.toLowerCase())) return title;
  return title.slice(code.length).trim().replace(/^\((.*)\)$/, '$1');
}

export function ResultsTable({ hits, norms = [], offset, selectedId, onSelect, onMoreNorms, query = '', onClosePreview,
  onLoadMore, onProject }: {
  hits: SearchHit[];
  /** Norms from the register that match the query. Register only: never norm text. */
  norms?: NormCard[];
  offset: number;
  selectedId: string | null;
  onSelect: (hit: SearchHit) => void;
  /** Show all norms; offered when norms were left out to keep files in view. */
  onMoreNorms?: () => void;
  /** The search words, passed on to the file page so it marks them. */
  query?: string;
  onClosePreview?: () => void;
  /** ↓ on the last row: load the next results, if there are more. */
  onLoadMore?: () => void;
  /** "Nur in Projekt … suchen" from the menu. */
  onProject?: (projectId: string) => void;
}) {
  const { rows, hidden } = mixByScore(norms, hits);
  const { rowProps, overlays } = useResultNav({ rows, selectedId, onSelect, query, onClosePreview, onLoadMore, onProject });

  return (
    <>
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
        {rows.map((row, at) => {
          if ('norm' in row) return <NormRow key={row.norm.id} norm={row.norm} rowProps={rowProps(row, at)} />;
          if (!('hit' in row)) return null;
          const { hit: h, index: i } = row;
          const href = fileHref(h, query);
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
            <tr className={h.id === selectedId ? 'selected' : undefined}
              aria-label={`${h.title || h.name}${h.project ? `, Projekt ${h.project.number}` : ''}`}
              {...rowProps(row, at)}>
              <td className="cell-mono" style={{ color: 'var(--d-faint)' }}>
                {String(offset + i + 1).padStart(2, '0')}
              </td>
              <td>
                <div className="doc-name">
                  {/* A normal link: click opens the file page, Ctrl/⌘-click or middle-click a new tab. */}
                  <Link to={href} className="link-reset doc-title" tabIndex={-1} {...stop}>
                    {h.title || h.name}
                  </Link>
                  <span className="ext">{h.ext}</span>
                  {h.text_searched === false && (
                    <span className="tag" title={h.text_note ?? undefined}>Nur Name durchsucht</span>
                  )}
                  <Copies hit={h} query={query} />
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
                  <PathCrumbs sourceId={h.source_id} sourceName={h.source} path={h.path} fileId={h.id} q={query} tabbable={false} />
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
              <td style={{ paddingTop: 13 }} {...stop}>
                <OpenButton hit={h} tabIndex={-1} />
              </td>
            </tr>
            </Fragment>
          );
        })}
      </tbody>
    </table>
    {overlays}
    </>
  );
}

/** On a Mac with the NAS mounted, open the file in the Finder; otherwise download it through Dossra. */
export function OpenButton({ hit, tabIndex }: { hit: Pick<SearchHit, 'id' | 'open_url'>; tabIndex?: number }) {
  const finder = finderHref(hit.open_url);
  if (finder) {
    return (
      <a className="open-button" href={finder} tabIndex={tabIndex}>
        Im Finder öffnen
      </a>
    );
  }
  return (
    <a className="open-button" href={documentFileUrl(hit.id)} target="_blank" rel="noreferrer" tabIndex={tabIndex}>
      Datei öffnen
    </a>
  );
}

/** A norm from the register as a row in the list: number, edition, status, the office's note and the viewer link. */
export function NormRow({ norm, rowProps }: { norm: NormCard; rowProps?: HTMLAttributes<HTMLElement> & { ref?: Ref<HTMLElement> } }) {
  const { ref, ...rest } = rowProps ?? {};
  return (
    <tr className="norm-row" ref={ref as Ref<HTMLTableRowElement>} aria-label={`${norm.code}, Ausgabe ${norm.edition ?? 'unbekannt'}`} {...rest}>
      <td className="cell-mono" style={{ color: 'var(--d-faint)' }}>Norm</td>
      <td>
        <div className="doc-name">
          <span className="norm-code">{norm.code}</span> {titleAfterCode(norm.code, norm.title)}
          <span className="tag" style={{ marginLeft: 6 }}>{norm.snippet ? `Volltext${norm.page ? `, ${norm.page}` : ''}` : 'Nur Verweis'}</span>
        </div>
        {norm.snippet
          ? <div className="snippet"><Parts parts={trimToHit(snippetParts(norm.snippet))} /></div>
          : norm.office_note && <div className="snippet">{norm.office_note}</div>}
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
          <a className="open-button" href={norm.viewer_url} target="_blank" rel="noreferrer" tabIndex={rowProps ? -1 : undefined}>
            {/* Register only: the link opens the publisher's page, not text indexed here. */}
            {norm.publisher === 'SIA' ? 'SIA-Viewer' : 'Beim Herausgeber'}
          </a>
        ) : null}
      </td>
    </tr>
  );
}
