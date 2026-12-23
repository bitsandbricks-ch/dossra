/**
 * Mouse and keyboard on search results (spec board "Klick", Idee 6), shared by the cards and the list.
 *
 * Click on a result selects it and shows the preview on the right; double-click, or a click on the title, opens the
 * file page; Ctrl/⌘-click or middle-click opens it in a new tab; right-click opens the menu. The results are one tab
 * stop: ↑ ↓ move (↓ on the last one loads more), Home/End, Enter opens, Ctrl+Enter in a new tab, Space shows or hides
 * the preview, Shift+F10 or the menu key opens the menu, Ctrl+Shift+C copies the NAS path, Esc closes the preview and
 * then goes back to the search field.
 */
import { useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import { detectOs, nasCopyText, type Os } from '../files/openOnNas';
import { useNavigate } from 'react-router-dom';
import { isAdmin, useOptionalUser } from '../../auth';
import { documentFileUrl, type NormCard, type ProjectHitCard, type SearchHit } from '../../api';
import { folderHref, folderOf } from '../files/folders';
import { ContextMenu, type MenuEntry } from './ContextMenu';

export type Row = { norm: NormCard } | { hit: SearchHit; index: number } | { project: ProjectHitCard };

export const rowKey = (row: Row) =>
  'norm' in row ? `norm:${row.norm.id}` : 'project' in row ? `projekt:${row.project.id}` : row.hit.id;

/** The file page for a result, at its best page, with the search words marked there. */
export function fileHref(hit: Pick<SearchHit, 'id' | 'page'>, query: string): string {
  const params = new URLSearchParams();
  if (query.trim()) params.set('q', query.trim());
  if (hit.page && /^\d+$/.test(hit.page)) params.set('seite', hit.page);
  const rest = params.toString();
  return `/dateien/${hit.id}${rest ? `?${rest}` : ''}`;
}

/** What to paste into the Finder or Explorer: \\nas\... on Windows, the smb:// address on a Mac, else source/path. */
export function nasPath(hit: Pick<SearchHit, 'open_url' | 'source' | 'path'>, os: Os = detectOs()): string {
  return nasCopyText(hit.open_url, `${hit.source ? `${hit.source}/` : ''}${hit.path}`, os);
}

const OPERATORS = new Set(['AND', 'OR', 'NOT', 'UND', 'ODER', 'NICHT']);

/** The plain words of a search, for a new exclusion rule: no operators, fields, excluded words or wildcards. */
export function searchWords(query: string): string[] {
  const words: string[] = [];
  let skip = false;
  for (const token of query.split(/\s+/)) {
    if (token === 'NOT' || token === 'NICHT') {
      skip = true; // the next word is one the search leaves out
      continue;
    }
    const was = skip;
    skip = false;
    if (!token || was || OPERATORS.has(token) || token.startsWith('-') || token.includes(':')) continue;
    const w = token.replace(/^[+(«„"]+|[)»“"~*?]+$/g, '');
    if (w.length > 1 && /^[\p{L}\p{N}.-]+$/u.test(w)) words.push(w);
  }
  return [...new Set(words)];
}

/** System › Ausschlüsse with the dialog open for this file, the search words filled in (board "Idee 21"). */
export function excludeHref(hit: Pick<SearchHit, 'path'>, query: string): string {
  const params = new URLSearchParams({ neu: 'datei', muster: hit.path });
  searchWords(query).forEach((w) => params.append('wort', w));
  return `/admin/ausschluesse?${params}`;
}

export interface NavOptions {
  rows: Row[];
  selectedId: string | null;
  onSelect: (hit: SearchHit) => void;
  query: string;
  onClosePreview?: () => void;
  onLoadMore?: () => void;
  onProject?: (projectId: string) => void;
}

export function useResultNav({ rows, selectedId, onSelect, query, onClosePreview, onLoadMore, onProject }: NavOptions) {
  const navigate = useNavigate();
  const admin = isAdmin(useOptionalUser());
  const [active, setActive] = useState<string | null>(null);
  const [menu, setMenu] = useState<{ row: Row; x: number; y: number } | null>(null);
  const [said, setSaid] = useState('');
  const els = useRef(new Map<string, HTMLElement>());
  const keys = rows.map(rowKey);
  // The one result in the tab order: the one last used, else the selected one, else the first.
  const current = active && keys.includes(active) ? active : selectedId && keys.includes(selectedId) ? selectedId : keys[0];

  const focusRow = (key: string | undefined) => {
    if (!key) return;
    setActive(key);
    els.current.get(key)?.focus();
  };
  const copy = (text: string, done: string) => {
    void navigator.clipboard?.writeText(text).then(() => setSaid(done), () => setSaid('Kopieren nicht möglich'));
  };
  const openNew = (href: string) => window.open(href, '_blank', 'noopener');

  const hrefOf = (row: Row) =>
    'norm' in row ? `/normen/${row.norm.id}` : 'project' in row ? `/projekte/${row.project.id}` : fileHref(row.hit, query);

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
    if ('project' in row) {
      const pr = row.project;
      const entries: MenuEntry[] = [
        { label: 'Projekt öffnen', icon: '↗', keys: 'Enter', onSelect: () => navigate(`/projekte/${pr.id}`) },
        { label: 'In neuem Tab öffnen', icon: '⧉', keys: 'Ctrl+Enter', onSelect: () => openNew(`/projekte/${pr.id}`) },
      ];
      if (onProject) entries.push('divider', { label: 'Nur hier suchen', icon: '⌕', onSelect: () => onProject(pr.id) });
      return entries;
    }
    const h = row.hit;
    const href = fileHref(h, query);
    const entries: MenuEntry[] = [
      { label: 'Öffnen', icon: '↗', keys: 'Enter', onSelect: () => navigate(href) },
      { label: 'In neuem Tab öffnen', icon: '⧉', keys: 'Ctrl+Enter', onSelect: () => openNew(href) },
      { label: 'Vorschau rechts', icon: '◧', keys: 'Leertaste', onSelect: () => onSelect(h) },
      ...(h.source_id ? [{
        label: 'Im Ordner anzeigen', icon: '▭',
        onSelect: () => navigate(folderHref(h.source_id!, folderOf(h.path), { datei: h.id, q: query })),
      }] : []),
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
    if (admin) {
      entries.push('divider', { label: 'Von der Suche ausnehmen …', icon: '⊘', onSelect: () => navigate(excludeHref(h, query)) });
    }
    return entries;
  }

  function onKeyDown(e: KeyboardEvent<HTMLElement>, row: Row, at: number) {
    if (e.target !== e.currentTarget) return; // keys inside a link or button in the result stay theirs
    const href = hrefOf(row);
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

  /** Props every result shares: one tab stop, keys, right-click; files also click, double-click. */
  const rowProps = (row: Row, at: number) => {
    const key = rowKey(row);
    const props = {
      ref: (el: HTMLElement | null) => {
        if (el) els.current.set(key, el);
        else els.current.delete(key);
      },
      tabIndex: key === current ? 0 : -1,
      onFocus: () => setActive(key),
      onKeyDown: (e: KeyboardEvent<HTMLElement>) => onKeyDown(e, row, at),
      onContextMenu: (e: MouseEvent) => {
        e.preventDefault();
        setActive(key);
        setMenu({ row, x: e.clientX, y: e.clientY });
      },
    };
    if (!('hit' in row)) return props;
    const hit = row.hit;
    return {
      ...props,
      onClick: () => {
        setActive(key);
        onSelect(hit);
      },
      onDoubleClick: () => navigate(fileHref(hit, query)),
      'aria-selected': hit.id === selectedId,
    };
  };

  /** The menu and the "copied" message; render once after the results. */
  const overlays = (
    <>
      <span className="bnb-sr-only" role="status">{said}</span>
      {said && <div className="copied" aria-hidden onAnimationEnd={() => setSaid('')}>{said}</div>}
      {menu && (
        <ContextMenu x={menu.x} y={menu.y} entries={entriesFor(menu.row)}
          label={`Aktionen für ${'norm' in menu.row ? menu.row.norm.code : 'project' in menu.row
            ? menu.row.project.name : menu.row.hit.title || menu.row.hit.name}`}
          onClose={() => {
            const key = rowKey(menu.row);
            setMenu(null);
            els.current.get(key)?.focus();
          }} />
      )}
    </>
  );

  return { rowProps, overlays };
}

/** Stop a click or double-click inside a result (a link, a button) from also selecting the result. */
export const stop = { onClick: (e: MouseEvent) => e.stopPropagation(), onDoubleClick: (e: MouseEvent) => e.stopPropagation() };
