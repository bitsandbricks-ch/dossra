/**
 * The search page. Everything that defines a search lives in the address (q, the filters art, typ, projekt,
 * quelle and jahr, then tab, sort, ansicht, doc, seite), so a search can be bookmarked, shared and reloaded:
 *
 *   /?q=holz UND brandschutz&art=dateien,normen&typ=pdf,word&projekt=<id>,<id>&jahr=2023&sort=neu&ansicht=liste&doc=<id>
 *
 * The search field, the Karten/Liste switch and the filter pills are in the shell (shell/SearchBar.tsx), on every
 * page. This page shows tabs (Alle, KI-Antwort, Dateien …) and under them the results as cards (board "Karten") or as
 * a list, with norms and projects among the files, and the opened file on the right. A question gets an answer from the AI above them (AnswerCard.tsx), if the office
 * uses that: short on Alle, in full with follow-up questions on the tab KI-Antwort (tab=ki).
 */
import { Menu } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { isAdmin, useOptionalUser } from '../../auth';
import { useFeatures } from '../../features';
import { ApiError, dataSearch, overview, search, type DataGroup, type Overview, type SearchHit, type SearchResult } from '../../api';
import { formatNumber, queryTokens } from '../../format';
import { useAnswer } from './ai';
import { AnswerCard, AnswerPreview, type OpenSource } from './AnswerCard';
import { DocumentViewer } from './DocumentViewer';
import { artCounts } from './counts';
import { DataGroups } from './DataGroups';
import { artNorms, artProjects, dataKinds, extensionsFor, fileExtensions, readFilters, wantsData } from './filters';
import { SavedAnswer, useSavedAnswers } from './SavedAnswers';
import { goOn } from '../chat/api';
import { setFound } from './found';
import { SaveSearchDialog } from '../saved/SaveSearchDialog';
import { rememberLastSearch } from './lastSearch';
import { ResultCards } from './ResultCards';
import { ResultsTable } from './ResultsTable';
import { ResultTabs } from './ResultTabs';
import { SourcePanel } from './SourcePanel';

export const PAGE_SIZE = 20;
/** The most results the address can ask for at once ("anzahl"); the server allows up to 1000. */
export const MAX_SHOWN = 1000;

/** How many results the address asks to show: whole pages of 20, at least one page. */
function shownFrom(params: URLSearchParams): number {
  const n = Number(params.get('anzahl'));
  if (!Number.isFinite(n) || n <= PAGE_SIZE) return PAGE_SIZE;
  return Math.min(MAX_SHOWN, Math.ceil(n / PAGE_SIZE) * PAGE_SIZE);
}

export function SearchPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const q = params.get('q') ?? '';
  const filters = readFilters(params);
  const { projekt, typ: types, quelle, jahr, ordner, unterordner } = filters;
  // Art and Dateityp together decide the file endings; Art also switches norms and project cards on or off.
  const extensions = fileExtensions(filters);
  const normen = artNorms(filters);
  const withProjects = artProjects(filters);
  const sort = params.get('sort') === 'neu' ? 'neu' : null;
  // "Trotzdem zeigen": search without the exclusion rules (System › Ausschlüsse).
  const ausschluss = params.get('ausschluss') === 'aus' ? 'aus' : null;
  const aiTab = params.get('tab') === 'ki';
  const savedTab = params.get('tab') === 'antworten';
  // The list has no project rows, so the tab Projekte always shows cards.
  const onlyProjects = filters.art?.length === 1 && filters.art[0] === 'projekte';
  const view = params.get('ansicht') === 'liste' && !onlyProjects ? 'liste' : 'karten';
  const docId = params.get('doc');
  const pageNo = params.get('seite') ? Number(params.get('seite')) : null;
  // "anzahl" keeps how many results were loaded, so going back to the list keeps your place.
  const shown = shownFrom(params);
  const shownRef = useRef(shown);
  shownRef.current = shown;

  const [result, setResult] = useState<SearchResult | null>(null);
  // "Weitere Treffer laden" appends the next pages here; a new search starts over.
  const [more, setMore] = useState<SearchHit[]>([]);
  const [nextOffset, setNextOffset] = useState(PAGE_SIZE);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const me = useOptionalUser();
  // Files show only through NAS groups, for admins too. Without any, every search is empty: say why.
  const noGroups = me !== null && me.nas_groups.length === 0;

  /**
   * Change some address values; null removes one. A new search or filter starts at the first
   * results again; opening a file (doc, seite) keeps what was loaded.
   */
  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    next.delete('offset'); // older addresses had pages; results now grow in place
    if (Object.keys(changes).some((k) => k !== 'doc' && k !== 'seite')) next.delete('anzahl');
    setParams(next);
  }

  // Result groups from public data (board "Idee 17"). All of them, for the tabs and the tab Alle; a chosen part has its own, longer list.
  const allGroups = useDataGroups(q, '*');
  const partGroups = useDataGroups(q, dataKinds(filters).join(','));
  const groups = !wantsData(filters) ? [] : filters.art === null ? allGroups : partGroups;

  const typesKey = extensions.join(',');
  const quelleKey = quelle.join(',');
  const projektKey = projekt.join(',');
  useEffect(() => {
    if (!q.trim()) {
      setResult(null);
      setFound(null);
      setFailure(null);
      return;
    }
    const ctrl = new AbortController();
    setLoading(true);
    setFailure(null);
    search({
      q, typ: typesKey ? typesKey.split(',') : [], projekt: projektKey ? projektKey.split(',') : [], quelle: quelleKey ? quelleKey.split(',') : [],
      jahr, sort, ausschluss, ordner, unterordner, offset: 0, limit: shownRef.current,
    }, ctrl.signal)
      .then((r) => {
        setResult(r);
        setFound(r.choices ?? null);
        setMore([]);
        setNextOffset(shownRef.current);
      })
      .catch((e) => {
        if (ctrl.signal.aborted) return;
        setResult(null);
        setFailure(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.');
      })
      .finally(() => !ctrl.signal.aborted && setLoading(false));
    return () => ctrl.abort();
  }, [q, typesKey, quelleKey, jahr, projektKey, sort, ausschluss, ordner, unterordner]);
  useEffect(() => () => setFound(null), []); // other pages offer everything again

  function loadMore() {
    setLoadingMore(true);
    search({
      q, typ: extensions, projekt, quelle, jahr, sort, ausschluss, ordner, unterordner, offset: nextOffset, limit: PAGE_SIZE,
    })
      .then((r) => {
        setMore((m) => {
          const seen = new Set([...(result?.hits ?? []), ...m].map((h) => h.id));
          return [...m, ...r.hits.filter((h) => !seen.has(h.id))];
        });
        setNextOffset(nextOffset + PAGE_SIZE);
        // Remember the new count without a new history entry, so Back still leaves the search.
        const next = new URLSearchParams(params);
        next.set('anzahl', String(nextOffset + PAGE_SIZE));
        setParams(next, { replace: true });
      })
      .catch((e) => setFailure(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.'))
      .finally(() => setLoadingMore(false));
  }

  // KI-Antwort: only once the results for exactly this text are there, so `ai` and `question` belong to it.
  const settled = result !== null && result.query === q && !result.error;
  const canAsk = settled && result.ai === true;
  // Saved answers of the office. The other filters ask for certain files, so there are none then.
  const wantSaved = settled && q.trim() !== '*' && types.length === 0 && quelle.length === 0 && jahr === null && ordner === null;
  const saved = useSavedAnswers(wantSaved ? q.trim() : null, projekt);
  // The tabs do not change what is asked, so switching between them never asks again. Dateityp and the other pills do.
  const ai = useAnswer({ q: q.trim(), projekt, typ: extensionsFor(types), quelle, jahr, ordner, unterordner, normen: types.length > 0 ? 'aus' : null },
    canAsk && result.question === true && q.trim().endsWith('?') && saved.ready && !saved.answered);
  // Opening the tab KI-Antwort asks by itself, plain words too. While typing there, only once the text has rested.
  const rested = useRested(q, 1500);
  const askHere = aiTab && canAsk && rested && q.trim() !== '*' && ai.canAsk && !ai.empty;
  useEffect(() => {
    if (askHere) ai.ask();
  }, [askHere]); // eslint-disable-line react-hooks/exhaustive-deps
  const showAiTab = canAsk && !ai.empty && q.trim() !== '*';
  const onAll = !aiTab && !savedTab && filters.art === null && normen !== 'nur'; // the tab Alle
  const [hideAnswer, setHideAnswer] = useState(false);
  const [openSource, setOpenSource] = useState<OpenSource | null>(null);
  useEffect(() => {
    setHideAnswer(false);
    setOpenSource(null);
  }, [ai.answer, q]);
  const fromSaved = openSource?.saved ? saved.items.find((x) => x.id === openSource.saved)?.answer : undefined;
  const cited = openSource?.saved ? fromSaved : openSource === null || openSource.turn === 0 ? ai.answer : ai.turns[openSource.turn - 1]?.answer;
  const sources = cited?.sources ?? [];
  const source = (fromSaved ? savedTab || onAll : canAsk && (aiTab || (onAll && !hideAnswer))) && openSource !== null && openSource.n <= sources.length ? openSource : null;
  // A question is searched by its words, so those are what to mark in a file.
  const asked = result?.question_words ?? [];
  const words = asked.length > 0 ? asked.map((w) => (w.includes(' ') ? `"${w}"` : w)).join(' ') : q;
  // A file or folder opened from here leads back to this search, filters and view included.
  useEffect(() => {
    if (settled) rememberLastSearch(words, params);
  }, [settled, words, params]);

  const openPlace = (x: OpenSource) => {
    setOpenSource(x);
    if (docId) update({ doc: null, seite: null });
  };
  const openSaved = (id: string) => (n: number) => openPlace({ saved: id, turn: 0, n });
  const savedOpen = (id: string) => (source?.saved === id ? source.n : null);
  const savedChanged = () => {
    setOpenSource(null); // its numbers may be others now
    saved.reload();
  };
  const goOnInChat = (id: string) => goOn(id).then((chat) => navigate(`/chat/${chat}`),
    (e) => setFailure(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.'));
  const askAgain = (question: string) => (canAsk ? () => update({ q: question, tab: 'ki', art: null, normen: null, doc: null, seite: null }) : undefined);
  const select = (hit: SearchHit) => {
    setOpenSource(null);
    update({ doc: hit.id, seite: null });
  };
  const allHits = result ? [...result.hits, ...more] : [];
  const selectedHit = allHits.find((h) => h.id === docId) ?? null;
  const { areas } = useFeatures();
  const projects = result && withProjects && areas.projects && projekt.length === 0 ? result.projects ?? [] : [];
  const filtered = types.length > 0 || projekt.length > 0 || quelle.length > 0 || jahr !== null || filters.art !== null || ordner !== null;
  // Normen: "aus" hides the register rows, "nur" hides the files. Norms come only with the first page.
  const norms = result && normen !== 'aus' ? result.norms : [];
  const hits = normen !== 'nur' ? allHits : [];
  const canLoadMore = result !== null && normen !== 'nur' && nextOffset < result.documents;

  // Next to the tabs: what applies to the whole list.
  const listActions = (
    <div className="result-actions">
      <button type="button" className="link-button" onClick={() => setSaving(true)}>Suche speichern</button>
      <Menu position="bottom-end" radius="md" shadow="md">
        <Menu.Target>
          <button type="button" className="sort-button">
            Sortieren: <b>{sort === 'neu' ? 'Neueste' : 'Relevanz'} ▾</b>
          </button>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Item onClick={() => update({ sort: null })} rightSection={sort === null ? '✓' : null}>Relevanz</Menu.Item>
          <Menu.Item onClick={() => update({ sort: 'neu' })} rightSection={sort === 'neu' ? '✓' : null}>Neueste zuerst</Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </div>
  );
  // Above the list: how many files, for which words, and the AI. The tabs count the kinds.
  const hasMeta = (result?.documents ?? 0) > 0 || asked.length > 0 || (canAsk && onAll);
  const metaRow = hasMeta && (
    <div className="search-meta result-meta">
      <span aria-live="polite">
        {loading ? 'Sucht …' : result && result.documents > 0 && (
          <><b>{formatNumber(result.documents)}</b> {result.documents === 1 ? 'Datei' : 'Dateien'}</>
        )}
        {asked.length > 0 && (
          <span>
            {' '}für {asked.length === 1 ? 'das Wort' : 'die Wörter'}{' '}
            {asked.map((w, i) => (
              <span key={w}>{i > 0 && (i === asked.length - 1 ? ' und ' : ', ')}<span className="op">{w}</span></span>
            ))}{' '}
            aus deiner Frage
          </span>
        )}
      </span>
      <span style={{ flex: 1 }} />
      {canAsk && onAll && ai.loading && <span className="ask-state" role="status"><span className="spinner" />KI liest die passenden Stellen …</span>}
      {canAsk && onAll && ai.nothing && <span className="ask-state" role="status">Die KI hat dazu nichts gefunden.</span>}
      {canAsk && onAll && ai.error && (
        <span className="ask-state" role="status">
          Keine KI-Antwort: {ai.error}{' '}
          <button type="button" className="link-button" onClick={ai.retry}>Nochmals versuchen</button>
        </span>
      )}
      {canAsk && onAll && ai.canAsk && q.trim() !== '*' && (
        <button type="button" className="outline-button ask-button" onClick={ai.ask}>Mit KI beantworten</button>
      )}
      {canAsk && onAll && ai.answer && hideAnswer && (
        <button type="button" className="link-button" onClick={() => setHideAnswer(false)}>KI-Antwort zeigen</button>
      )}
    </div>
  );

  return (
    <>
      {loading && !result && <div className="search-meta"><span className="mono">Sucht …</span></div>}
      <SaveSearchDialog opened={saving} onClose={() => setSaving(false)} search={{ query: q, types, project_id: projekt.length === 1 ? projekt[0] : null }}
        note={projekt.length > 1 ? 'Eine gespeicherte Suche kann nur ein Projekt enthalten. Diese wird ohne Projektfilter gespeichert.' : undefined} />

      {!q.trim() && <StartView onProject={(id) => update({ projekt: id })} onExample={(ex) => update({ q: ex })} />}

      {noGroups && (
        <div className="notice error" role="alert">
          <span className="label">Keine NAS-Gruppen</span>
          <div>
            Deinem Konto ist keine NAS-Gruppe zugeordnet. Darum findest du keine Dateien, auch als Admin.{' '}
            {isAdmin(me) ? (
              <>Ordne dir unter <Link to="/admin/personen">System › Personen</Link> die Gruppen zu, die du auf dem NAS hast.</>
            ) : (
              'Bitte eine Admin-Person, dir deine NAS-Gruppen zuzuordnen.'
            )}
          </div>
        </div>
      )}

      {failure && (
        <div className="notice error" role="alert">
          <span className="label">Suche fehlgeschlagen</span>
          <div>{failure}</div>
        </div>
      )}

      {result && (
        <div className="search-body">
          <div className="results-col">
          <div className="results-top">
            <ResultTabs filters={filters} counts={artCounts(result)} data={allGroups} ai={showAiTab} onAi={aiTab}
              saved={saved.items.length} onSaved={savedTab} onChange={update} />
            {!aiTab && !savedTab && listActions}
          </div>
          {aiTab ? (
            <div className="answer-col">
              {canAsk && ai.answer ? (
                <AnswerCard key={ai.answer.question} answer={ai.answer} turns={ai.turns} open={source} onAsk={ai.askMore} onOpen={openPlace} />
              ) : (
                <div className="card answer-empty" role="status">
                  {!settled || ai.loading ? <span className="ask-state"><span className="spinner" />KI liest die passenden Stellen …</span>
                    : !canAsk ? 'KI-Antworten sind ausgeschaltet.'
                      : ai.error ? <span>Keine KI-Antwort: {ai.error} <button type="button" className="link-button" onClick={ai.retry}>Nochmals versuchen</button></span>
                        : ai.empty ? 'Die KI hat dazu nichts gefunden.'
                          : q.trim() === '*' ? 'Gib eine Frage oder Stichwörter ein.'
                            : <span className="ask-state"><span className="spinner" />KI liest gleich die passenden Stellen …</span>}
                  <button type="button" className="link-button" onClick={() => update({ tab: null })}>Alle Treffer ansehen</button>
                </div>
              )}
            </div>
          ) : savedTab ? (
            <div className="answer-col cards">
              {saved.items.map((x) => (
                <SavedAnswer key={x.id} item={x} full open={savedOpen(x.id)} onOpen={openSaved(x.id)} onGoOn={() => goOnInChat(x.id)} onAgain={askAgain(x.question)} onChanged={savedChanged} />
              ))}
              {saved.items.length === 0 && (
                <div className="card answer-empty" role="status">
                  {wantSaved && !saved.ready ? 'Sucht …' : 'Dazu gibt es keine gespeicherte Antwort, deren Quellen du alle öffnen darfst.'}
                  <button type="button" className="link-button" onClick={() => update({ tab: null })}>Alle Treffer ansehen</button>
                </div>
              )}
            </div>
          ) : (
          <>
          {onAll && !ai.answer && saved.items.length > 0 && (
            <SavedAnswer item={saved.items[0]} full={false} open={savedOpen(saved.items[0].id)} onOpen={openSaved(saved.items[0].id)}
              onMore={() => update({ tab: 'antworten', doc: null, seite: null })} more={saved.items.length - 1}
              onGoOn={() => goOnInChat(saved.items[0].id)} onAgain={askAgain(saved.items[0].question)} onChanged={savedChanged} />
          )}
          {canAsk && onAll && ai.answer && !hideAnswer && (
            <AnswerPreview answer={ai.answer} talk={ai.turns.length} open={source} onOpen={openPlace}
              onHide={() => setHideAnswer(true)} onMore={() => update({ tab: 'ki', doc: null, seite: null })} />
          )}
          {metaRow}
          {/* No file found but public data was: show only the data groups, not a "nicht gefunden" card above them. */}
          {(hits.length > 0 || norms.length > 0 || projects.length > 0 || result.error !== null || groups.length === 0) && (
          <section className={view === 'liste' ? 'planliste-wrap' : 'cards-wrap'} aria-label="Treffer">
            {result.error ? (
              <div className="notice" role="alert">
                <span className="label">Suchbegriff unklar</span>
                <div>{result.error}</div>
              </div>
            ) : hits.length === 0 && norms.length === 0 && projects.length === 0 ? (
              <div className="notice">
                <span className="label">Nicht gefunden</span>
                <div>Nichts gefunden. Prüfe die Schreibweise{filtered ? ' oder suche im ganzen Archiv' : ''}.</div>
                {filtered && (
                  <div>
                    <button type="button" className="open-button"
                      onClick={() => update({ typ: null, projekt: null, quelle: null, jahr: null, art: null, normen: null, ordner: null, unterordner: null })}>
                      Im ganzen Archiv suchen
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <>
                {view === 'liste' ? (
                  <ResultsTable hits={hits} norms={norms} offset={0} selectedId={docId} onSelect={select}
                    onMoreNorms={() => update({ art: 'normen', normen: null })} query={words}
                    onClosePreview={() => update({ doc: null, seite: null })}
                    onLoadMore={canLoadMore && !loadingMore ? loadMore : undefined}
                    onProject={(id) => update({ projekt: id, doc: null, seite: null, ...(onlyProjects ? { art: null } : {}) })} />
                ) : (
                  <ResultCards hits={hits} norms={norms} projects={projects} selectedId={docId} onSelect={select}
                    onMoreNorms={() => update({ art: 'normen', normen: null })} query={words}
                    onClosePreview={() => update({ doc: null, seite: null })}
                    onLoadMore={canLoadMore && !loadingMore ? loadMore : undefined}
                    onProject={(id) => update({ projekt: id, doc: null, seite: null, ...(onlyProjects ? { art: null } : {}) })} />
                )}
                <div className="list-foot load-foot">
                  {canLoadMore && <LoadOnScroll onVisible={loadMore} busy={loadingMore} />}
                  {canLoadMore && (
                    <button type="button" className="outline-button" onClick={loadMore} disabled={loadingMore}>
                      Weitere Treffer laden
                    </button>
                  )}
                  {result.documents > 0 && normen !== 'nur' && (
                    <span>
                      {formatNumber(hits.length)} von {formatNumber(result.documents)} angezeigt
                      {canLoadMore ? ' · Position bleibt beim Zurückgehen erhalten' : ''}
                    </span>
                  )}
                  <span>Treffer nur aus Ordnern, für die du auf dem NAS Rechte hast. Dossra ist eine Recherchehilfe, keine Prüfung.</span>
                </div>
              </>
            )}
          </section>
          )}
          {normen !== 'nur' && (
            <HiddenNote hidden={result.hidden ?? 0} by={result.hidden_by ?? []} showing={ausschluss === 'aus'}
              onShow={() => update({ ausschluss: 'aus' })} onHide={() => update({ ausschluss: null })} />
          )}
          <DataGroups groups={groups} onOnly={(key) => update({ art: key, normen: null })} />
          </>
          )}
          </div>

          {source !== null && (
            <aside className="aside panel-dock">
              <SourcePanel sources={sources} n={source.n} query={words} onOpen={(n) => setOpenSource({ ...source, n })} onClose={() => setOpenSource(null)} />
            </aside>
          )}
          {docId && source === null && (
            <aside className="aside panel-dock">
              <DocumentViewer id={docId} hit={selectedHit} query={words} page={pageNo}
                onPage={(no) => update({ seite: String(no) })} onClose={() => update({ doc: null, seite: null })} />
            </aside>
          )}
        </div>
      )}
    </>
  );
}

/** True once `value` has not changed for `ms`; true at the start. */
function useRested(value: string, ms: number): boolean {
  const [last, setLast] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setLast(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return last === value;
}

/** Public data that fits the search: all parts ("*") or some (keys with commas), none for "". If it fails, the files still show. */
function useDataGroups(q: string, parts: string): DataGroup[] {
  const [groups, setGroups] = useState<DataGroup[]>([]);
  useEffect(() => {
    if (!q.trim() || !parts) {
      setGroups([]);
      return;
    }
    const ctrl = new AbortController();
    dataSearch(q, parts === '*' ? [] : parts.split(','), ctrl.signal)
      .then((r) => setGroups(r.groups), () => !ctrl.signal.aborted && setGroups([]));
    return () => ctrl.abort();
  }, [q, parts]);
  return groups;
}

/**
 * Under the results: how many files the exclusion rules hid (board "Idee 21"), with a button to show them anyway.
 * While they are shown, a button to hide them again.
 */
export function HiddenNote({ hidden, by, showing, onShow, onHide }: {
  hidden: number;
  by: string[];
  showing: boolean;
  onShow: () => void;
  onHide: () => void;
}) {
  if (showing) {
    return (
      <div className="hidden-note">
        <span>Ausgeblendete Dateien werden angezeigt.</span>
        <button type="button" className="link-button" onClick={onHide}>Wieder ausblenden</button>
      </div>
    );
  }
  if (hidden === 0) return null;
  return (
    <div className="hidden-note">
      <span>
        {formatNumber(hidden)} {hidden === 1 ? 'Datei' : 'Dateien'} durch Regeln ausgeblendet
        {by.length > 0 && <> ({by.join(', ')})</>}
      </span>
      <button type="button" className="link-button" onClick={onShow}>Trotzdem zeigen</button>
    </div>
  );
}

/**
 * Loads the next results when the end of the list scrolls into view ("Lädt beim Scrollen weitere 20 …").
 * The button below stays for keyboards and for browsers without IntersectionObserver.
 */
function LoadOnScroll({ onVisible, busy }: { onVisible: () => void; busy: boolean }) {
  const el = useRef<HTMLDivElement>(null);
  const latest = useRef(onVisible);
  latest.current = onVisible;
  useEffect(() => {
    if (busy || !el.current || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) latest.current();
    }, { rootMargin: '200px' });
    io.observe(el.current);
    return () => io.disconnect();
  }, [busy]);
  return (
    <div ref={el} className="load-hint" aria-hidden={!busy}>
      {busy && <><span className="spinner" />Lädt weitere {PAGE_SIZE} …</>}
    </div>
  );
}

/** With nothing typed: recent projects to search in, and a few examples of the search language. */
function StartView({ onProject, onExample }: { onProject: (id: string) => void; onExample: (q: string) => void }) {
  const [data, setData] = useState<Overview | null>(null);
  useEffect(() => {
    overview().then(setData, () => setData(null));
  }, []);
  const examples = ['Brandschutz UND Holzbau', '"Geländerhöhe"', 'Fenster* NICHT Offerte', 'typ:pdf Baubewilligung'];
  const { areas, labels } = useFeatures();

  return (
    <div className="search-body fade">
      {areas.projects && <section className="planliste-wrap" aria-label={`Aktive ${labels.projects}`}>
        <table className="planliste">
          <thead>
            <tr>
              <th style={{ width: 80 }}>{labels.project}</th>
              <th>Name</th>
              <th>Phase</th>
            </tr>
          </thead>
          <tbody>
            {(data?.projects ?? []).map((p) => (
              <tr key={p.id} onClick={() => onProject(p.id)}>
                <td className="pnr">{p.number}</td>
                <td>
                  <button type="button" onClick={(e) => { e.stopPropagation(); onProject(p.id); }} className="link-reset">
                    {p.name}
                  </button>
                </td>
                <td style={{ color: 'var(--d-muted)' }}>{p.phase ?? ''}</td>
              </tr>
            ))}
            {data && data.projects.length === 0 && (
              <tr>
                <td colSpan={3} style={{ color: 'var(--d-muted)' }}>Noch keine aktiven {labels.projects}.</td>
              </tr>
            )}
          </tbody>
        </table>
        <div className="list-foot">{labels.project} wählen, um nur darin zu suchen.</div>
      </section>}
      <aside className="aside">
        <section className="schild">
          <div className="schild-head">
            <span className="label" style={{ fontSize: 10 }}>Beispiele</span>
          </div>
          <div className="schild-body">
            {examples.map((ex) => (
              <button key={ex} type="button" className="chip-add" style={{ textAlign: 'left' }} onClick={() => onExample(ex)}>
                {queryTokens(ex).map((t, i) => (t.op ? <span key={i} className="op">{t.text}</span> : <span key={i}>{t.text}</span>))}
              </button>
            ))}
            <div style={{ color: 'var(--d-muted)' }}>
              Jeder Treffer nennt Dokument und Seite. Dossra ist eine Recherchehilfe, keine Prüfung.
            </div>
          </div>
        </section>
      </aside>
    </div>
  );
}
