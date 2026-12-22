/**
 * Gespeicherte Suchen: your own, your teams', your projects' and the whole office's, as a Planliste.
 * Opening one goes to the search page with the query and filters filled in.
 */
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import { TYPE_FILTERS } from '../search/filters';
import { deleteSaved, listSaved, markSeen, type SavedSearch, type Scope } from './api';
import { SaveSearchDialog } from './SaveSearchDialog';
import { SCOPE_LABELS, SCOPE_ORDER, scopeText, searchHref } from './scope';

export function SavedSearchesPage() {
  const [items, setItems] = useState<SavedSearch[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Scope | null>(null);
  const [editing, setEditing] = useState<SavedSearch | null>(null);

  const load = useCallback(() => {
    listSaved().then(setItems, (err) => setError(err instanceof ApiError ? err.message : 'Laden fehlgeschlagen.'));
  }, []);
  useEffect(load, [load]);

  async function remove(x: SavedSearch) {
    if (!window.confirm(`«${x.name}» löschen? ${x.scope === 'privat' ? '' : 'Sie verschwindet für alle.'}`)) return;
    try {
      await deleteSaved(x.id);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Löschen fehlgeschlagen.');
    }
  }

  if (error) {
    return (
      <div className="notice error" role="alert">
        <span className="label">Fehler</span>
        <div>{error}</div>
      </div>
    );
  }
  if (items === null) return <div className="label">Lädt …</div>;

  const shown = items.filter((x) => filter === null || x.scope === filter);
  const groups = SCOPE_ORDER.map((scope) => ({ scope, rows: shown.filter((x) => x.scope === scope) })).filter((g) => g.rows.length);

  return (
    <>
      <div className="search-head">
        <div className="label">Gespeicherte Suchen</div>
        <div className="search-meta" role="group" aria-label="Filter nach Sichtbarkeit">
          <button type="button" className={filter === null ? 'chip' : 'chip-add'} onClick={() => setFilter(null)}>
            Alle <span className="mono">{items.length}</span>
          </button>
          {SCOPE_ORDER.map((scope) => (
            <button key={scope} type="button" className={filter === scope ? 'chip' : 'chip-add'} onClick={() => setFilter(scope)}>
              {SCOPE_LABELS[scope]} <span className="mono">{items.filter((x) => x.scope === scope).length}</span>
            </button>
          ))}
        </div>
      </div>

      {items.length === 0 ? (
        <div className="notice">
          <span className="label">Noch nichts gespeichert</span>
          <div>
            Such etwas auf der <Link to="/">Suche</Link> und wähl «Suche speichern». Du kannst sie für dich, dein Team,
            ein Projekt oder das ganze Büro speichern.
          </div>
        </div>
      ) : (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr>
                <th>Name</th>
                <th>Suche</th>
                <th>Für</th>
                <th>Von</th>
                <th />
              </tr>
            </thead>
            {groups.map((g) => (
              <tbody key={g.scope}>
                {g.rows.map((x) => (
                  <tr key={x.id}>
                    <td>
                      <Link to={searchHref(x)} onClick={() => void markSeen(x.id)} className="doc-name" style={{ color: 'inherit', textDecoration: 'none' }}>
                        {x.name}
                      </Link>
                    </td>
                    <td>
                      <span className="mono">{x.query || '–'}</span>
                      {x.types.map((t) => (
                        <span key={t} className="ext">{TYPE_FILTERS.find((f) => f.key === t)?.label ?? t}</span>
                      ))}
                      {x.project && x.scope !== 'projekt' && <div className="pnr">{x.project.number} {x.project.name}</div>}
                    </td>
                    <td>
                      <span className="tag">{scopeText(x)}</span>
                    </td>
                    <td className="cell-mono">{x.mine ? 'ich' : (x.owner ?? '–')}</td>
                    <td style={{ whiteSpace: 'nowrap', textAlign: 'right' }}>
                      <Link to={searchHref(x)} onClick={() => void markSeen(x.id)} className="open-button">Öffnen</Link>
                      {x.can_edit && (
                        <>
                          {' '}
                          <button type="button" className="chip-add" onClick={() => setEditing(x)} aria-label={`${x.name} ändern`}>
                            Ändern
                          </button>{' '}
                          <button type="button" className="chip-add" onClick={() => void remove(x)} aria-label={`${x.name} löschen`}>
                            Löschen
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
          <div className="list-foot">Alle sehen in einer gespeicherten Suche nur die Dateien, die sie auf dem NAS öffnen dürfen.</div>
        </div>
      )}

      <SaveSearchDialog opened={editing !== null} existing={editing ?? undefined} onClose={() => setEditing(null)} onSaved={load} />
    </>
  );
}
