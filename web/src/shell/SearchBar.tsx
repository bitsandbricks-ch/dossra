/**
 * The search bar on every page (layout "Variante B"): a 44 px field with the filter pills under it, in the content
 * column below the header. Enter opens the search page with the query; the pills filter it.
 *
 * On the search page ("/") the field and the pills show and change the address (q, projekt, typ, quelle, jahr,
 * normen). On any other page they start empty and take you to the search page.
 *
 * ⌘K (Ctrl+K) or "/" puts the cursor in the field from anywhere. On System and Meldungen only the field shows: the
 * filter pills would only be in the way there.
 */
import { Popover } from '@mantine/core';
import { useHotkeys } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { searchOptions, type SearchOptions } from '../api';
import { FilterBar } from '../pages/search/FilterBar';
import { useArtCounts } from '../pages/search/counts';
import { filterParams, readFilters, type Filters } from '../pages/search/filters';

/** Pages that show the search field without the filter pills. */
const FIELD_ONLY = ['/admin', '/meldungen'];

export function SearchBar() {
  const { pathname } = useLocation();
  const onSearchPage = pathname === '/';
  const fieldOnly = FIELD_ONLY.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const q = onSearchPage ? params.get('q') ?? '' : '';
  const filters = readFilters(onSearchPage ? params : new URLSearchParams());
  const [draft, setDraft] = useState(q);
  const [options, setOptions] = useState<SearchOptions | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const counts = useArtCounts();
  // Karten (default) or Liste, on the search page only; kept in the address as ansicht=liste.
  const view = params.get('ansicht') === 'liste' ? 'liste' : 'karten';

  useEffect(() => setDraft(q), [q]); // back button, links, another page
  useEffect(() => {
    searchOptions().then(setOptions, () => setOptions(null));
  }, []);

  const focus = () => {
    input.current?.focus();
    input.current?.select();
  };
  // ⌘K works while typing in another field; "/" only outside fields.
  useHotkeys([['mod+K', focus]], []);
  useHotkeys([['/', focus]]);

  /** Go to the search page with these changes to the address (null removes a value). */
  function go(changes: Record<string, string | null>) {
    const next = new URLSearchParams(onSearchPage ? params : undefined);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    next.delete('offset');
    next.delete('anzahl'); // a new search or filter starts at the first results
    if (onSearchPage) setParams(next);
    else navigate(`/?${next.toString()}`);
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    go({ q: draft.trim() || null, doc: null, seite: null });
  }

  return (
    <div className="searchbar">
      <form role="search" onSubmit={submit} className="searchbar-form">
        <div className="searchbar-field">
          <IconSearch size={18} stroke={1.8} aria-hidden className="searchbar-icon" />
          <input ref={input} id="q" className="searchbar-input" value={draft} onChange={(e) => setDraft(e.currentTarget.value)}
            placeholder="Projekt, Norm, Adresse oder Stichwort" aria-label="Suche im Büroarchiv" autoComplete="off"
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
      </form>
      {!fieldOnly && (
        <FilterBar filters={filters} options={options} counts={onSearchPage ? counts : null}
          onChange={(changes: Partial<Filters>) => go({ ...filterParams(changes), q: draft.trim() || null })} />
      )}
    </div>
  );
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
          <dd>Felder: projekt, typ, titel, ordner, datei, inhalt, jahr, quelle.</dd>
        </dl>
      </Popover.Dropdown>
    </Popover>
  );
}
