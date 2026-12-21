/**
 * The results list: norms from the register and files, by relevance. A norm sits above the first file that scores
 * lower than it; without scores (older server) norms come first. Number, document, project and phase,
 * where in the file, date.
 */
import { Fragment, useRef, useState, type HTMLAttributes, type KeyboardEvent, type MouseEvent, type Ref } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { documentFileUrl, type NormCard, type SearchHit } from '../../api';
import { ContextMenu, type MenuEntry } from './ContextMenu';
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

/** The file page for a result, at its best page, with the search words marked there. */
export function fileHref(hit: Pick<SearchHit, 'id' | 'page'>, query: string): string {
  const params = new URLSearchParams();
  if (query.trim()) params.set('q', query.trim());
  if (hit.page && /^\d+$/.test(hit.page)) params.set('seite', hit.page);
  const rest = params.toString();
  return `/dateien/${hit.id}${rest ? `?${rest}` : ''}`;
}

/** What to paste into the Finder or Explorer: the smb:// address if the server knows it, else source/path. */
export function nasPath(hit: Pick<SearchHit, 'open_url' | 'source' | 'path'>): string {
  return hit.open_url ?? `${hit.source ? `${hit.source}/` : ''}${hit.path}`;
}

const rowKey = (row: Row) => ('norm' in row ? `norm:${row.norm.id}` : row.hit.id);

/**
 * Mouse and keyboard (spec board "Klick", Idee 6). Click on a row selects it and shows the preview on the right;
 * double-click, or a click on the title, opens the file page; Ctrl/⌘-click or middle-click opens it in a new tab;
 * right-click opens the menu. The list is one tab stop: ↑ ↓ move (↓ on the last row loads more), Enter opens,
 * Ctrl+Enter in a new tab, Space shows or hides the preview, Shift+F10 or the menu key opens the menu, Ctrl+Shift+C
 * copies the NAS path, Esc closes the preview and then goes back to the search field.
 */
export function ResultsTable({ hits, norms = [], offset, selectedId, onSelect, onMoreNorms, query = '', onClosePreview,
  onLoadMore, onProject }: {
  hits: SearchHit[];
  /** Norms from the register that match the query. Register only: never norm text. */
  norms?: NormCard[];
  offset: number;
  selectedId: string | null;
  onSelect: (hit: SearchHit) => void;
  /** Show all norms (the Normen filter "Nur Normen"); offered when norms were left out to keep files in view. */
  onMoreNorms?: () => void;
  /** The search words, passed on to the file page so it marks them. */
  query?: string;
  onClosePreview?: () => void;
  /** ↓ on the last row: load the next results, if there are more. */
  onLoadMore?: () => void;
  /** "Nur in Projekt … suchen" from the menu. */
  onProject?: (projectId: string) => void;
}) {
  const navigate = useNavigate();
  const { rows, hidden } = mixByScore(norms, hits);
  const [active, setActive] = useState<string | null>(null);
  const [menu, setMenu] = useState<{ row: Row; x: number; y: number } | null>(null);
  const [said, setSaid] = useState('');
  const rowEls = useRef(new Map<string, HTMLTableRowElement>());
  const keys = rows.map(rowKey);
  // The one row in the tab order: the one last used, else the selected one, else the first.
  const current = active && keys.includes(active) ? active : selectedId && keys.includes(selectedId) ? selectedId : keys[0];

  const focusRow = (key: string | undefined) => {
    if (!key) return;
    setActive(key);
    rowEls.current.get(key)?.focus();
  };

  const copy = (text: string, done: string) => {
    void navigator.clipboard?.writeText(text).then(() => setSaid(done), () => setSaid('Kopieren nicht möglich'));
  };

  const openNew = (href: string) => window.open(href, '_blank', 'noopener');

  function entriesFor(row: Row): MenuEntry[] {
    if ('norm' in row) {
      const n = row.norm;
      return [
        { label: 'Im Register öffnen', icon: '↗', keys: 'Enter', onSelect: () => navigate(`/normen/${n.id}`) },
        { label: 'In neuem Tab öffnen', icon: '⧉', keys: 'Ctrl+Enter', onSelect: () => openNew(`/normen/${n.id}`) },
        'divider',
        { label: 'Nummer kopieren', icon: '⎘', onSelect: () => copy(n.code, `${n.code} kopiert`) },
      ];
    }
    const h = row.hit;
    const href = fileHref(h, query);
    const entries: MenuEntry[] = [
      { label: 'Öffnen', icon: '↗', keys: 'Enter', onSelect: () => navigate(href) },
      { label: 'In neuem Tab öffnen', icon: '⧉', keys: 'Ctrl+Enter', onSelect: () => openNew(href) },
      { label: 'Vorschau rechts', icon: '◧', keys: 'Leertaste', onSelect: () => onSelect(h) },
      'divider',
      { label: 'Herunterladen', icon: '↓', onSelect: () => openNew(documentFileUrl(h.id)) },
      { label: 'NAS-Pfad kopieren', icon: '⎘', keys: 'Ctrl+Shift+C', onSelect: () => copy(nasPath(h), 'NAS-Pfad kopiert') },
      {
        label: 'Link für Kolleg:innen kopieren', icon: '🔗',
        onSelect: () => copy(`${window.location.origin}/dateien/${h.id}`, 'Link kopiert'),
      },
    ];
    if (h.project && onProject) {
      const id = h.project.id;
      entries.push('divider', { label: `Nur in Projekt ${h.project.number} suchen`, icon: '⌕', onSelect: () => onProject(id) });
    }
    return entries;
  }

  function onRowKeyDown(e: KeyboardEvent<HTMLTableRowElement>, row: Row, at: number) {
    if (e.target !== e.currentTarget) return; // keys inside a link or button in the row stay theirs
    const href = 'norm' in row ? `/normen/${row.norm.id}` : fileHref(row.hit, query);
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (e.key === 'ArrowDown' && at === keys.length - 1) onLoadMore?.();
      else focusRow(keys[at + (e.key === 'ArrowDown' ? 1 : -1)]);
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      focusRow(keys[e.key === 'Home' ? 0 : keys.length - 1]);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (mod) openNew(href);
      else navigate(href);
    } else if (e.key === ' ' && 'hit' in row) {
      e.preventDefault();
      if (row.hit.id === selectedId) onClosePreview?.();
      else onSelect(row.hit);
    } else if ((e.key === 'F10' && e.shiftKey) || e.key === 'ContextMenu') {
      e.preventDefault();
      const r = e.currentTarget.getBoundingClientRect();
      setMenu({ row, x: r.left + 48, y: r.top + 28 });
    } else if (mod && e.shiftKey && e.key.toLowerCase() === 'c' && 'hit' in row) {
      e.preventDefault();
      copy(nasPath(row.hit), 'NAS-Pfad kopiert');
    } else if (e.key === 'Escape') {
      e.preventDefault();
      if (selectedId) onClosePreview?.();
      else document.getElementById('q')?.focus();
    }
  }

  /** Props every row shares: one tab stop, keys, right-click. */
  const rowProps = (row: Row, at: number) => {
    const key = rowKey(row);
    return {
      ref: (el: HTMLTableRowElement | null) => {
        if (el) rowEls.current.set(key, el);
        else rowEls.current.delete(key);
      },
      tabIndex: key === current ? 0 : -1,
      onFocus: () => setActive(key),
      onKeyDown: (e: KeyboardEvent<HTMLTableRowElement>) => onRowKeyDown(e, row, at),
      onContextMenu: (e: MouseEvent) => {
        e.preventDefault();
        setActive(key);
        setMenu({ row, x: e.clientX, y: e.clientY });
      },
    };
  };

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
            <tr className={h.id === selectedId ? 'selected' : undefined} aria-selected={h.id === selectedId}
              aria-label={`${h.title || h.name}${h.project ? `, Projekt ${h.project.number}` : ''}`}
              onClick={() => { setActive(h.id); onSelect(h); }}
              onDoubleClick={() => navigate(href)}
              {...rowProps(row, at)}>
              <td className="cell-mono" style={{ color: 'var(--d-faint)' }}>
                {String(offset + i + 1).padStart(2, '0')}
              </td>
              <td>
                <div className="doc-name">
                  {/* A normal link: click opens the file page, Ctrl/⌘-click or middle-click a new tab. */}
                  <Link to={href} className="link-reset doc-title" tabIndex={-1}
                    onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
                    {h.title || h.name}
                  </Link>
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
              <td style={{ paddingTop: 13 }} onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
                <OpenButton hit={h} tabIndex={-1} />
              </td>
            </tr>
            </Fragment>
          );
        })}
      </tbody>
    </table>
    <span className="bnb-sr-only" role="status">{said}</span>
    {said && <div className="copied" aria-hidden onAnimationEnd={() => setSaid('')}>{said}</div>}
    {menu && (
      <ContextMenu x={menu.x} y={menu.y} entries={entriesFor(menu.row)}
        label={`Aktionen für ${'norm' in menu.row ? menu.row.norm.code : menu.row.hit.title || menu.row.hit.name}`}
        onClose={() => {
          const key = rowKey(menu.row);
          setMenu(null);
          rowEls.current.get(key)?.focus();
        }} />
    )}
    </>
  );
}

/** On a Mac with the NAS mounted, open the file in the Finder; otherwise download it through Dossra. */
export function OpenButton({ hit, tabIndex }: { hit: Pick<SearchHit, 'id' | 'open_url'>; tabIndex?: number }) {
  if (hit.open_url) {
    return (
      <a className="open-button" href={hit.open_url} tabIndex={tabIndex}>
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
export function NormRow({ norm, rowProps }: { norm: NormCard; rowProps?: HTMLAttributes<HTMLTableRowElement> & { ref?: Ref<HTMLTableRowElement> } }) {
  return (
    <tr className="norm-row" aria-label={`${norm.code}, Ausgabe ${norm.edition ?? 'unbekannt'}`} {...rowProps}>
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
          <a className="open-button" href={norm.viewer_url} target="_blank" rel="noreferrer" tabIndex={rowProps ? -1 : undefined}>
            {/* Register only: the link opens the publisher's page, not text indexed here. */}
            {norm.publisher === 'SIA' ? 'SIA-Viewer' : 'Beim Herausgeber'}
          </a>
        ) : null}
      </td>
    </tr>
  );
}
