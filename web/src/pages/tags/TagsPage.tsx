/**
 * Tags: the office's tag tree. A click on a tag shows its files on the search page. Here tags are created, renamed, moved
 * and deleted; putting them on a file happens on the file page (FileTags.tsx). Rules: docs/tags.md.
 */
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import { formatNumber } from '../../format';
import { useSearchPath } from '../../shell/nav';
import { deleteTag, listTags, tagHref, type Tag } from './api';
import { TagDialog, type TagDraft } from './TagDialog';
import './tags.css';

export function TagsPage() {
  const searchPath = useSearchPath();
  const [tags, setTags] = useState<Tag[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<TagDraft | null>(null);

  const load = useCallback(() => {
    listTags().then((list) => {
      setTags(list);
      setError(null);
    }, (e) => setError(e instanceof ApiError ? e.message : 'Laden fehlgeschlagen.'));
  }, []);
  useEffect(load, [load]);

  async function remove(t: Tag) {
    if (!window.confirm(`Tag «${t.path}» löschen? Er verschwindet von allen Dateien, für alle im Büro. Die Dateien bleiben.`)) return;
    setError(null);
    try {
      await deleteTag(t.id);
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Löschen fehlgeschlagen.');
    }
  }

  return (
    <>
      <div className="search-head tags-head">
        <div>
          <div className="label">Tags</div>
          <p>Tags ordnen Dateien über Ordner hinweg. Sie gelten fürs ganze Büro und bleiben in Dossra, die Dateien auf dem NAS ändern sich nicht.</p>
        </div>
        <button type="button" className="primary-button" onClick={() => setDraft({ parent_id: null })}>Neuer Tag</button>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {tags === null ? (!error && <div className="label">Lädt …</div>) : tags.length === 0 ? (
        <div className="notice">
          <span className="label">Noch keine Tags</span>
          <div>Leg hier den ersten an, oder öffne eine Datei und gib ihr einen Tag, zum Beispiel «Projekt &gt; Phase &gt; Plan».</div>
        </div>
      ) : (
        <div className="planliste-wrap">
          <table className="planliste tags-table">
            <thead>
              <tr>
                <th>Tag</th>
                <th>Dateien</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {tags.map((t) => (
                <tr key={t.id}>
                  <td style={{ paddingLeft: 14 + t.level * 24 }}>
                    <Link to={tagHref(t.id, searchPath)} className="doc-name" style={{ color: 'inherit', textDecoration: 'none' }} title={t.path}>{t.name}</Link>
                  </td>
                  <td className="cell-mono">{formatNumber(t.files)}</td>
                  <td>
                    <div className="actions">
                      <button type="button" className="chip-add" aria-label={`Untertag zu ${t.path}`} onClick={() => setDraft({ parent_id: t.id })}>Untertag</button>
                      {t.can_edit && (
                        <>
                          <button type="button" className="chip-add" aria-label={`${t.path} ändern`} onClick={() => setDraft({ tag: t, parent_id: t.parent_id })}>Ändern</button>
                          <button type="button" className="chip-add" aria-label={`${t.path} löschen`} onClick={() => void remove(t)}>Löschen</button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="list-foot">Gezählt sind Dateien, die du öffnen darfst, mit den Untertags. Ändern und löschen können Admins und wer den Tag erstellt hat.</div>
        </div>
      )}
      <TagDialog draft={draft} tags={tags ?? []} onClose={() => setDraft(null)} onSaved={load} />
    </>
  );
}
