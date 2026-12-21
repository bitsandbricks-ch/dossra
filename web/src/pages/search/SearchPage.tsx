/**
 * The search page. Everything that defines a search lives in the address (q, typ, projekt, offset,
 * doc, seite), so a search can be bookmarked, shared and reloaded:
 *
 *   /?q=holz UND brandschutz&typ=pdf,word&projekt=<id>&doc=<id>&seite=3
 *
 * The search term is the headline (44 px on an ink line); results come as a Planliste; norms from
 * the register and the opened document sit on the right.
 */
import { Menu } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError, overview, search, type Overview, type SearchHit, type SearchResult } from '../../api';
import { formatDuration, formatNumber, queryTokens } from '../../format';
import { DocumentViewer } from './DocumentViewer';
import { extensionsFor, parseTypes, TYPE_FILTERS } from './filters';
import { SaveSearchDialog } from '../saved/SaveSearchDialog';
import { NormCard } from './NormCard';
import { ResultsTable } from './ResultsTable';

export const PAGE_SIZE = 20;

export function SearchPage() {
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const types = parseTypes(params.get('typ'));
  const projekt = params.get('projekt');
  const offset = Math.max(0, Number(params.get('offset')) || 0);
  const docId = params.get('doc');
  const pageNo = params.get('seite') ? Number(params.get('seite')) : null;

  const [draft, setDraft] = useState(q);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Keep the field in step when the address changes (back button, ⌘K).
  useEffect(() => setDraft(q), [q]);

  /** Change some address values; null removes one. Every new search starts at the first result. */
  function update(changes: Record<string, string | null>, keepOffset = false) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    if (!keepOffset) next.delete('offset');
    setParams(next);
  }

  const typesKey = types.join(',');
  useEffect(() => {
    if (!q.trim()) {
      setResult(null);
      setFailure(null);
      return;
    }
    const ctrl = new AbortController();
    setLoading(true);
    setFailure(null);
    search({ q, typ: extensionsFor(typesKey ? typesKey.split(',') : []), projekt, offset, limit: PAGE_SIZE }, ctrl.signal)
      .then((r) => setResult(r))
      .catch((e) => {
        if (ctrl.signal.aborted) return;
        setResult(null);
        setFailure(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.');
      })
      .finally(() => !ctrl.signal.aborted && setLoading(false));
    return () => ctrl.abort();
  }, [q, typesKey, projekt, offset]);

  function submit(e: FormEvent) {
    e.preventDefault();
    update({ q: draft.trim() || null, doc: null, seite: null });
  }

  function toggleType(key: string) {
    const next = types.includes(key) ? types.filter((t) => t !== key) : [...types, key];
    update({ typ: next.join(',') || null });
  }

  const select = (hit: SearchHit) => update({ doc: hit.id, seite: null }, true);
  const selectedHit = result?.hits.find((h) => h.id === docId) ?? null;
  const projectCount = result ? new Set(result.hits.map((h) => h.project?.id).filter(Boolean)).size : 0;
  const filtered = types.length > 0 || projekt !== null;

  return (
    <>
      <form className="search-head" onSubmit={submit} role="search">
        <div className="row label">
          <label htmlFor="q">Suche im Büroarchiv</label>
          <span>Enter sucht</span>
        </div>
        <input id="q" className="search-input" value={draft} onChange={(e) => setDraft(e.currentTarget.value)}
          placeholder="Projekt, Norm oder Stichwort" autoComplete="off" spellCheck={false} autoFocus />
        <div className="search-meta">
          {result && (
            <span className="mono" style={{ textTransform: 'uppercase', letterSpacing: '0.04em' }} aria-live="polite">
              <b>{formatNumber(result.documents)}</b> Treffer · <b>{formatNumber(result.pages)}</b> Seiten
              {projectCount > 0 && <> · <b>{projectCount}</b> {projectCount === 1 ? 'Projekt' : 'Projekte'}</>} ·{' '}
              <b>{formatDuration(result.took_ms)}</b>
            </span>
          )}
          {loading && <span className="mono">Sucht …</span>}
          {result && <span style={{ color: '#a1a1aa' }}>|</span>}
          <span>
            Suchsprache: <span className="op">UND</span> <span className="op">ODER</span> <span className="op">NICHT</span>{' '}
            <span className="op">"Phrase"</span> <span className="op">Holz*</span> <span className="op">projekt:2417</span>{' '}
            <span className="op">typ:pdf</span>
          </span>
          <span style={{ flex: 1 }} />
          <span style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {projekt && (
              <button type="button" className="chip" onClick={() => update({ projekt: null })} aria-label="Projektfilter entfernen">
                Projekt: {result?.scope ? `${result.scope.number} ${result.scope.name}` : '…'} ×
              </button>
            )}
            {types.map((key) => (
              <button key={key} type="button" className="chip" onClick={() => toggleType(key)}
                aria-label={`Filter ${TYPE_FILTERS.find((f) => f.key === key)?.label} entfernen`}>
                Typ: {TYPE_FILTERS.find((f) => f.key === key)?.label} ×
              </button>
            ))}
            <Menu position="bottom-end">
              <Menu.Target>
                <button type="button" className="chip-add">+ Filter</button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>Dateityp</Menu.Label>
                {TYPE_FILTERS.map((f) => (
                  <Menu.Item key={f.key} onClick={() => toggleType(f.key)} rightSection={types.includes(f.key) ? '✓' : null}>
                    {f.label}
                  </Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
            {q.trim() && (
              <button type="button" className="chip-add" onClick={() => setSaving(true)}>Suche speichern</button>
            )}
          </span>
        </div>
      </form>
      {/* Outside the form: the dialog has its own form, and React sends submit events up through portals. */}
      <SaveSearchDialog opened={saving} onClose={() => setSaving(false)} search={{ query: q, types, project_id: projekt }} />

      {!q.trim() && <StartView onProject={(id) => update({ projekt: id })} onExample={(ex) => update({ q: ex })} />}

      {failure && (
        <div className="notice error" role="alert">
          <span className="label">Suche fehlgeschlagen</span>
          <div>{failure}</div>
        </div>
      )}

      {result && (
        <div className="search-body">
          <section className="planliste-wrap" aria-label="Planliste">
            {result.error ? (
              <div className="notice" role="alert">
                <span className="label">Suchbegriff unklar</span>
                <div>{result.error}</div>
              </div>
            ) : result.hits.length === 0 ? (
              <div className="notice">
                <span className="label">Nicht gefunden</span>
                <div>Nichts gefunden. Prüfe die Schreibweise{filtered ? ' oder suche im ganzen Archiv' : ''}.</div>
                {filtered && (
                  <div>
                    <button type="button" className="open-button" onClick={() => update({ typ: null, projekt: null })}>
                      Im ganzen Archiv suchen
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <>
                <ResultsTable hits={result.hits} offset={result.offset} selectedId={docId} onSelect={select} />
                <div className="list-foot">
                  {result.offset > 0 && (
                    <button type="button" className="open-button" onClick={() => update({ offset: String(Math.max(0, offset - PAGE_SIZE)) }, true)}>
                      Zurück
                    </button>
                  )}
                  {result.offset + result.hits.length < result.documents && (
                    <button type="button" className="open-button" onClick={() => update({ offset: String(offset + PAGE_SIZE) }, true)}>
                      Weitere {formatNumber(Math.min(PAGE_SIZE, result.documents - result.offset - result.hits.length))} Treffer
                    </button>
                  )}
                  <span>Treffer nur aus Ordnern, für die du auf dem NAS Rechte hast. Dossra ist eine Recherchehilfe, keine Prüfung.</span>
                </div>
              </>
            )}
          </section>

          <aside className="aside">
            {docId && (
              <DocumentViewer id={docId} hit={selectedHit} query={q} page={pageNo}
                onPage={(no) => update({ seite: String(no) }, true)} onClose={() => update({ doc: null, seite: null }, true)} />
            )}
            {result.norms.length > 0 && (
              <>
                <div className="label">Normen im Register</div>
                {result.norms.map((n) => <NormCard key={n.id} norm={n} />)}
              </>
            )}
          </aside>
        </div>
      )}
    </>
  );
}

/** With nothing typed: recent projects to search in, and a few examples of the search language. */
function StartView({ onProject, onExample }: { onProject: (id: string) => void; onExample: (q: string) => void }) {
  const [data, setData] = useState<Overview | null>(null);
  useEffect(() => {
    overview().then(setData, () => setData(null));
  }, []);
  const examples = ['Brandschutz UND Holzbau', '"Geländerhöhe"', 'Fenster* NICHT Offerte', 'typ:pdf Baubewilligung'];

  return (
    <div className="search-body fade">
      <section className="planliste-wrap" aria-label="Aktive Projekte">
        <table className="planliste">
          <thead>
            <tr>
              <th style={{ width: 80 }}>Projekt</th>
              <th>Name</th>
              <th>Phase</th>
            </tr>
          </thead>
          <tbody>
            {(data?.projects ?? []).map((p) => (
              <tr key={p.id} onClick={() => onProject(p.id)}>
                <td className="pnr">{p.number}</td>
                <td>
                  <button type="button" onClick={(e) => { e.stopPropagation(); onProject(p.id); }} style={{ all: 'unset', cursor: 'pointer' }}>
                    {p.name}
                  </button>
                </td>
                <td style={{ color: 'var(--d-muted)' }}>{p.phase ?? ''}</td>
              </tr>
            ))}
            {data && data.projects.length === 0 && (
              <tr>
                <td colSpan={3} style={{ color: 'var(--d-muted)' }}>Noch keine aktiven Projekte.</td>
              </tr>
            )}
          </tbody>
        </table>
        <div className="list-foot">Projekt wählen, um nur darin zu suchen.</div>
      </section>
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
