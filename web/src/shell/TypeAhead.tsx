/**
 * Search as you type (spec board "Tippen", Idee 1).
 *
 * On the search page the results themselves follow the field (SearchBar.tsx). On every other page, typing opens this
 * panel under the field: counts per kind, recent searches, words to complete, the best three files and matching
 * projects and norms. Enter still opens all results; ↑ ↓ choose, Enter opens the chosen one, Tab takes the first word
 * offered, Esc closes. Everything comes from /api/search, so it shows only what the person may see.
 */
import { useEffect, useState, type ReactNode } from 'react';
import { search, type SearchResult } from '../api';
import { snippetParts, trimToHit } from '../format';
import { Parts } from '../pages/search/Parts';

/** Wait this long after the last key before asking the server. */
export const TYPE_DELAY_MS = 250;
/** Start suggesting from this many characters. */
export const MIN_CHARS = 2;

const RECENT_KEY = 'dossra.recent-searches';

/** The last searches on this computer, newest first (kept in the browser only). */
export function recentSearches(): string[] {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]');
    return Array.isArray(list) ? list.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

export function rememberSearch(q: string) {
  const text = q.trim();
  if (text.length < MIN_CHARS) return;
  // Typing "hol", then "holz" is one search: a refinement replaces the newest entry instead of adding one.
  const [newest, ...rest] = recentSearches();
  const refines = newest !== undefined && (text.startsWith(newest) || newest.startsWith(text));
  const others = (refines ? rest : [newest, ...rest]).filter((x) => x !== undefined && x !== text);
  const kept = [text, ...others].slice(0, 10);
  const info = recentInfo();
  const next: Record<string, RecentInfo> = {};
  for (const k of kept) if (info[k]) next[k] = info[k];
  next[text] = { at: new Date().toISOString(), hits: info[text]?.hits };
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(kept));
    localStorage.setItem(RECENT_INFO_KEY, JSON.stringify(next));
  } catch {
    // private mode or full: recent searches are a convenience only
  }
}

const RECENT_INFO_KEY = 'dossra.recent-search-info';

/** When a recent search was made and how many files it found (Start page "Zuletzt gesucht"). */
export interface RecentInfo {
  at: string;
  hits?: number;
}

export function recentInfo(): Record<string, RecentInfo> {
  try {
    const v = JSON.parse(localStorage.getItem(RECENT_INFO_KEY) ?? '{}');
    return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  } catch {
    return {};
  }
}

/** The search page found ``hits`` files for ``q``: kept with the recent search, if it is one. */
export function rememberHits(q: string, hits: number) {
  const text = q.trim();
  const info = recentInfo();
  if (!info[text] || info[text].hits === hits) return;
  info[text] = { ...info[text], hits };
  try {
    localStorage.setItem(RECENT_INFO_KEY, JSON.stringify(info));
  } catch {
    // see rememberSearch
  }
}

/** Words in the results that start with the last word typed: "holzel" -> "Holzelementbau". */
export function completions(typed: string, r: Pick<SearchResult, 'hits'>, max = 3): string[] {
  const last = typed.trim().split(/\s+/).pop() ?? '';
  if (last.length < MIN_CHARS || /[*"():]/.test(last)) return [];
  const lower = last.toLowerCase();
  const seen = new Map<string, number>();
  for (const h of r.hits) {
    const text = `${h.title ?? ''} ${h.name} ${(h.snippet ?? '').replace(/<\/?b>/g, '')}`;
    for (const w of text.split(/[^\p{L}\p{N}-]+/u)) {
      if (w.length > last.length && w.toLowerCase().startsWith(lower)) seen.set(w, (seen.get(w) ?? 0) + 1);
    }
  }
  return [...seen.entries()].sort((a, b) => b[1] - a[1]).slice(0, max).map(([w]) => w);
}

/** The typed text with its last word replaced by a completion. */
export const complete = (typed: string, word: string) => typed.trim().replace(/\S+$/, word) + ' ';

export type Choice =
  | { kind: 'recent' | 'term'; text: string }
  | { kind: 'file'; id: string; href: string }
  | { kind: 'project' | 'norm'; id: string; href: string };

/** Ask the server while typing; the answer for the latest text wins. */
export function useTypeAhead(text: string, enabled: boolean) {
  const [result, setResult] = useState<SearchResult | null>(null);
  const [for_, setFor] = useState('');
  useEffect(() => {
    const q = text.trim();
    if (!enabled || q.length < MIN_CHARS) {
      setResult(null);
      return;
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      search({ q, limit: 20 }, ctrl.signal).then((r) => {
        setResult(r);
        setFor(q);
      }, () => undefined);
    }, TYPE_DELAY_MS);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [text, enabled]);
  return result && for_ ? { result, for: for_ } : null;
}

/** The choices in the panel, in the order ↑ ↓ walks them. */
export function choicesFor(typed: string, r: SearchResult): Choice[] {
  const t = typed.trim().toLowerCase();
  const recent = recentSearches().filter((x) => x.toLowerCase().startsWith(t) && x.toLowerCase() !== t).slice(0, 2);
  const q = encodeURIComponent(typed.trim());
  return [
    ...recent.map((text) => ({ kind: 'recent' as const, text })),
    ...completions(typed, r).map((text) => ({ kind: 'term' as const, text })),
    ...r.hits.slice(0, 3).map((h) => ({ kind: 'file' as const, id: h.id, href: `/dateien/${h.id}?q=${q}` })),
    ...(r.projects ?? []).slice(0, 2).map((p) => ({ kind: 'project' as const, id: p.id, href: `/projekte/${p.id}` })),
    ...r.norms.slice(0, 2).map((n) => ({ kind: 'norm' as const, id: n.id, href: `/normen/${n.id}` })),
  ];
}

export const choiceId = (c: Choice) => `ta-${c.kind}-${'id' in c ? c.id : c.text}`;

export function TypeAheadPanel({ typed, result, choices, active, onChoose, onKind }: {
  typed: string;
  result: SearchResult;
  choices: Choice[];
  active: number;
  onChoose: (c: Choice) => void;
  /** A count at the top: all results, or only files, projects or norms (an Art filter). */
  onKind: (art: string | null) => void;
}) {
  const hits = new Map(result.hits.map((h) => [h.id, h]));
  const projects = new Map((result.projects ?? []).map((p) => [p.id, p]));
  const norms = new Map(result.norms.map((n) => [n.id, n]));
  const option = (c: Choice, body: ReactNode) => {
    const i = choices.indexOf(c);
    return (
      <div key={choiceId(c)} id={choiceId(c)} role="option" aria-selected={i === active}
        className={i === active ? 'ta-option active' : 'ta-option'}
        onMouseDown={(e) => e.preventDefault()} onClick={() => onChoose(c)}>
        {body}
      </div>
    );
  };
  const group = (label: string, kinds: Choice['kind'][]) => {
    const list = choices.filter((c) => kinds.includes(c.kind));
    if (!list.length) return null;
    return (
      <div role="group" aria-label={label} className="ta-group">
        <div className="ta-label">{label}</div>
        {list.map((c) => {
          if (c.kind === 'recent') return option(c, <><span className="ta-icon">↺</span><span>{c.text}</span></>);
          if (c.kind === 'term') return option(c, <><span className="ta-icon">Aa</span><span><b>{c.text}</b></span></>);
          if (c.kind === 'file') {
            const h = hits.get(c.id)!;
            return option(c, (
              <>
                <span className="ext">{h.ext.toUpperCase()}</span>
                <span className="ta-main">
                  <span className="ta-title">{h.title || h.name}</span>
                  {h.snippet && <span className="ta-snippet"><Parts parts={trimToHit(snippetParts(h.snippet))} /></span>}
                </span>
                <span className="ta-where">
                  {[h.page && /^\d+$/.test(h.page) ? `S. ${h.page}` : null, h.project?.number].filter(Boolean).join(' · ')}
                </span>
              </>
            ));
          }
          if (c.kind === 'project') {
            const p = projects.get(c.id)!;
            return option(c, (
              <>
                <span className="pnr">{p.number}</span>
                <span className="ta-main"><span className="ta-title">{p.name}</span>
                  <span className="ta-snippet">Projekt{p.phase ? ` · ${p.phase}` : ''} · {p.hits} Treffer</span></span>
              </>
            ));
          }
          if (c.kind !== 'norm') return null;
          const n = norms.get(c.id)!;
          return option(c, (
            <>
              <span className="norm-code">{n.code}</span>
              <span className="ta-main"><span className="ta-title">{n.title}</span>
                <span className="ta-snippet">Normenregister · {n.edition ? `Ausgabe ${n.edition}` : 'Ausgabe unbekannt'} · nur Verweis</span></span>
            </>
          ));
        })}
      </div>
    );
  };
  const files = Object.values(result.ext_counts ?? {}).reduce((a, b) => a + b, 0) || result.documents;
  const kinds: [string, string | null, number][] = [
    ['Alles', null, result.documents + (result.projects?.length ?? 0) + result.norms.length],
    ['Dateien', 'dateien,3d,bilder,plaene', files],
    ['Projekte', 'projekte', result.projects?.length ?? 0],
    ['Normen', 'normen', result.norms.length],
  ];
  return (
    <div className="ta-panel" onMouseDown={(e) => e.preventDefault()}>
      <div className="ta-kinds">
        {kinds.map(([label, art, n]) => (
          <button key={label} type="button" tabIndex={-1} className={art === null ? 'on' : undefined} onClick={() => onKind(art)}>
            {label} <span className="mono">{n}</span>
          </button>
        ))}
      </div>
      <div role="listbox" id="ta-list" aria-label={`Vorschläge für ${typed.trim()}`}>
        {group('Zuletzt gesucht', ['recent'])}
        {group('Suchbegriffe', ['term'])}
        {group('Dateien · Treffer im Text', ['file'])}
        {group('Projekte und Normen', ['project', 'norm'])}
        {choices.length === 0 && <div className="ta-empty">Nichts gefunden. Prüfe die Schreibweise.</div>}
      </div>
      <div className="ta-foot">
        <span><kbd>Enter</kbd> alle {result.documents} Treffer</span>
        <span><kbd>↑</kbd> <kbd>↓</kbd> wählen</span>
        <span><kbd>Tab</kbd> Begriff übernehmen</span>
        <span><kbd>Esc</kbd> schliessen</span>
      </div>
    </div>
  );
}

/** The panel under the empty field: the last searches, newest first (board "Leer"). */
export function RecentPanel({ choices, active, onChoose }: { choices: Choice[]; active: number; onChoose: (c: Choice) => void }) {
  return (
    <div className="ta-panel" onMouseDown={(e) => e.preventDefault()}>
      <div role="listbox" id="ta-list" aria-label="Zuletzt gesucht">
        <div role="group" aria-label="Zuletzt gesucht" className="ta-group">
          <div className="ta-label">Zuletzt gesucht</div>
          {choices.map((c, i) => 'text' in c && (
            <div key={choiceId(c)} id={choiceId(c)} role="option" aria-selected={i === active}
              className={i === active ? 'ta-option active' : 'ta-option'} onClick={() => onChoose(c)}>
              <span className="ta-icon">↺</span><span>{c.text}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
