/**
 * The search bar (layout "Variante B"): a 44 px field with the filter pills under it, in the content column below the
 * header. Which pages show it: searchBarFor() in nav.tsx. Enter opens the search page with the query; the pills
 * filter it.
 *
 * On the search page ("/") the field and the pills show and change the address (q, art, typ, projekt, quelle, jahr),
 * and the results follow the field as you type. In a folder (/dateien/ordner/…) the field searches that folder and
 * stays there: it changes `q` of the folder page, which marks the matches. On any other page typing opens suggestions
 * (TypeAhead.tsx, board "Tippen"), and Enter takes you to the search page. There the field starts empty. The empty field shows the last
 * searches (board "Leer"); a search counts once you press Enter, pick a suggestion or stop typing where results follow
 * the field.
 *
 * ⌘K (Ctrl+K) or "/" puts the cursor in the field; on a page without the bar they open the search page. In folders and
 * on Grundlagen only the field shows: the filter pills would only be in the way there.
 */
import { Popover } from '@mantine/core';
import { useHotkeys } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { searchOptions, type SearchOptions } from '../api';
import { FilterBar } from '../pages/search/FilterBar';
import { filterParams, readFilters, type Filters } from '../pages/search/filters';
import { useFound } from '../pages/search/found';
import { useOptionalUser } from '../auth';
import { searchPathFor } from './nav';
import {
  choiceId, choicesFor, complete, MIN_CHARS, RecentPanel, recentSearches, rememberSearch, TYPE_DELAY_MS, TypeAheadPanel,
  useTypeAhead, type Choice,
} from './TypeAhead';

/** Pages that show the search field without the filter pills. */
const FIELD_ONLY = ['/grundlagen'];

export function SearchBar() {
  const { pathname } = useLocation();
  const mode = useOptionalUser()?.mode;
  const searchPath = searchPathFor(mode);
  const onSearchPage = pathname === searchPath;
  const inFolder = pathname.startsWith('/dateien/ordner/');
  const live = onSearchPage || inFolder; // the page follows the field as you type
  // At home (privat mode) the pills show on the search page only; elsewhere they would crowd the Start page.
  const fieldOnly = inFolder || (mode === 'privat' && !onSearchPage) || FIELD_ONLY.includes(pathname);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const q = live ? params.get('q') ?? '' : '';
  const filters = readFilters(onSearchPage ? params : new URLSearchParams());
  const [draft, setDraft] = useState(q);
  const [options, setOptions] = useState<SearchOptions | null>(null);
  const found = useFound();
  const input = useRef<HTMLInputElement>(null);
  // With results on the page, the tabs above them choose the kind (ResultTabs.tsx); before that, and elsewhere, the Art pill.
  const withTabs = onSearchPage && q.trim() !== '';
  // Karten (default) or Liste, on the search page only; kept in the address as ansicht=liste.
  const view = params.get('ansicht') === 'liste' ? 'liste' : 'karten';

  // What this bar last put in the address while typing, so that answer does not overwrite newer keys.
  const pushed = useRef<string | null>(null);
  /** The search that is about to follow the typing. */
  const typing = useRef<ReturnType<typeof setTimeout>>(undefined);
  const [panelOpen, setPanelOpen] = useState(false);
  const [active, setActive] = useState(-1);
  // Other pages: suggestions under the field while typing. The search page shows the results themselves instead.
  const ahead = useTypeAhead(draft, panelOpen && !live);
  // An empty field shows the last searches instead, on every page (board "Leer").
  const recent: Choice[] = panelOpen && !draft.trim() ? recentSearches().slice(0, 5).map((text) => ({ kind: 'recent', text })) : [];
  const showRecent = recent.length > 0;
  const showPanel = panelOpen && !live && ahead !== null && draft.trim().length >= MIN_CHARS;
  const choices = showRecent ? recent : ahead ? choicesFor(draft, ahead.result) : [];
  const open = showPanel || showRecent;

  useEffect(() => {
    if (q !== pushed.current) setDraft(q); // back button, links, another page
    pushed.current = null;
  }, [q]);
  useEffect(() => setPanelOpen(false), [pathname]);
  useEffect(() => setActive(-1), [ahead?.for, showRecent]);

  // The search page and the folder follow the field as you type (Mike: "Search on type not only on enter"). The first search
  // gets its own history entry; refining it replaces that entry, so Back does not step through every letter.
  useEffect(() => {
    if (!live) return;
    const text = draft.trim();
    // A lone * (all files, newest first, board "Stern") is one character but a whole search.
    if (text === q.trim() || (text.length > 0 && text.length < MIN_CHARS && text !== '*')) return;
    typing.current = setTimeout(() => {
      const next = question(text);
      pushed.current = next ?? '';
      if (text !== '*') rememberSearch(text); // searches made by typing count as searches too
      go({ q: next, doc: null, seite: null }, q.trim() !== '');
    }, TYPE_DELAY_MS);
    return () => clearTimeout(typing.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft, live]);
  // Again whenever a filter menu opens: the page can stay open for days while the index grows. A failed load keeps the
  // last list.
  const loadOptions = () => { searchOptions().then(setOptions, () => {}); };
  useEffect(loadOptions, []);

  const focus = () => {
    input.current?.focus();
    input.current?.select();
  };
  // ⌘K works while typing in another field; "/" only outside fields.
  useHotkeys([['mod+K', focus]], []);
  useHotkeys([['/', focus]]);

  /** What to search for. A tag alone is a question too: without words, show all its files ("*"). */
  const question = (text: string, tags = filters.tag) => text.trim() || (tags.length ? '*' : null);

  /** Go to the search page, or stay in the folder, with these changes to the address (null removes a value). */
  function go(changes: Record<string, string | null>, replace = false) {
    const next = new URLSearchParams(live ? params : undefined);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    next.delete('offset');
    next.delete('anzahl'); // a new search or filter starts at the first results
    if (inFolder && !next.get('q')) next.delete('nur');
    if (live) setParams(next, { replace });
    else navigate(`${searchPath}?${next.toString()}`);
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    setPanelOpen(false);
    rememberSearch(draft);
    const next = question(draft);
    pushed.current = next ?? '';
    go({ q: next, doc: null, seite: null });
  }

  function choose(c: Choice) {
    if (c.kind === 'term') {
      setDraft(complete(draft, c.text));
      return;
    }
    setPanelOpen(false);
    if (c.kind === 'recent') {
      setDraft(c.text);
      rememberSearch(c.text);
      go({ q: c.text, doc: null, seite: null });
    } else if ('href' in c) {
      rememberSearch(draft);
      navigate(c.href);
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (!open) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = choices.length;
      if (n) setActive((a) => (e.key === 'ArrowDown' ? (a + 1) % n : a <= 0 ? n - 1 : a - 1));
    } else if (e.key === 'Enter' && active >= 0 && choices[active]) {
      e.preventDefault();
      choose(choices[active]);
    } else if (e.key === 'Tab' && !e.shiftKey) {
      const term = choices[active]?.kind === 'term' ? choices[active] : choices.find((c) => c.kind === 'term');
      if (term && 'text' in term) {
        e.preventDefault();
        setDraft(complete(draft, term.text));
      }
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setPanelOpen(false);
    }
  }

  return (
    <div className="searchbar">
      <form role="search" onSubmit={submit} className="searchbar-form">
        <div className="searchbar-field">
          <IconSearch size={18} stroke={1.8} aria-hidden className="searchbar-icon" />
          <input ref={input} id="q" className="searchbar-input" value={draft}
            onChange={(e) => {
              setDraft(e.currentTarget.value);
              setPanelOpen(true);
            }}
            onKeyDown={onKeyDown} onFocus={() => setPanelOpen(true)} onBlur={() => setPanelOpen(false)}
            role="combobox" aria-expanded={open} aria-controls={open ? 'ta-list' : undefined}
            aria-autocomplete="list"
            aria-activedescendant={open && choices[active] ? choiceId(choices[active]) : undefined}
            placeholder={inFolder ? 'In diesem Ordner und seinen Unterordnern suchen' : mode === 'privat' ? 'Datei, Foto, Rechnung oder Stichwort' : 'Projekt, Norm, Adresse, Stichwort oder Frage'}
            aria-label={inFolder ? 'Suche in diesem Ordner' : mode === 'privat' ? 'Suche' : 'Suche im Büroarchiv'} autoComplete="off"
            spellCheck={false} autoFocus={onSearchPage && !q} />
          <SyntaxHelp />
          <kbd className="searchbar-kbd" aria-hidden>⌘K</kbd>
        </div>
        {onSearchPage && (
          <div className="view-toggle" role="group" aria-label="Ansicht">
            {(['karten', 'liste'] as const).map((v) => (
              <button key={v} type="button" aria-pressed={view === v} className={view === v ? 'on' : undefined}
                onClick={() => {
                  const next = new URLSearchParams(params);
                  if (v === 'liste') next.set('ansicht', 'liste');
                  else next.delete('ansicht');
                  setParams(next, { replace: true });
                }}>
                {v === 'karten' ? 'Karten' : 'Liste'}
              </button>
            ))}
          </div>
        )}
        {showRecent && <RecentPanel choices={recent} active={active} onChoose={choose} />}
        {showPanel && ahead && (
          <TypeAheadPanel typed={draft} result={ahead.result} choices={choices} active={active} onChoose={choose}
            onKind={(art) => {
              setPanelOpen(false);
              rememberSearch(draft);
              go({ q: draft.trim() || null, art });
            }} />
        )}
      </form>
      {!fieldOnly && (
        <FilterBar withArt={!withTabs} filters={filters} options={options} found={found} onOpen={loadOptions}
          onChange={(changes: Partial<Filters>) => {
            clearTimeout(typing.current); // it still has the old filters; what is typed goes along here
            go({ ...filterParams(changes), q: question(draft, changes.tag) });
          }} />
      )}
    </div>
  );
}

/** ⌘K and "/" on pages without the search bar: open the search page, whose empty field takes the cursor. */
export function SearchShortcut() {
  const navigate = useNavigate();
  const searchPath = searchPathFor(useOptionalUser()?.mode);
  const open = () => navigate(searchPath);
  useHotkeys([['mod+K', open]], []);
  useHotkeys([['/', open]]);
  return null;
}

/** "Suchsprache": the query language in short, as in docs/search.md. */
function SyntaxHelp() {
  return (
    <Popover position="bottom-end" width={340} shadow="md" radius="md">
      <Popover.Target>
        <button type="button" className="searchbar-help">Suchsprache</button>
      </Popover.Target>
      <Popover.Dropdown>
        <dl className="syntax">
          <dt><span className="op">UND</span> <span className="op">ODER</span> <span className="op">NICHT</span></dt>
          <dd>Alle Wörter müssen vorkommen (Standard), eines davon, oder nicht.</dd>
          <dt><span className="op">"genaue Phrase"</span></dt>
          <dd>Genau diese Wortfolge.</dd>
          <dt><span className="op">Holz*</span> <span className="op">*</span></dt>
          <dd>Beliebige Endung. Nur * zeigt alle Dateien, die du sehen darfst.</dd>
          <dt><span className="op">projekt:2205</span> <span className="op">typ:pdf</span> <span className="op">jahr:2024</span></dt>
          <dd>Felder: projekt, typ, titel, ordner, datei, inhalt, jahr, quelle, tag.</dd>
        </dl>
      </Popover.Dropdown>
    </Popover>
  );
}
