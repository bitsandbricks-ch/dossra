/**
 * Result groups from public data (board "Idee 17"): one card per part with its own search, e.g. "Ausschreibungen".
 * Stored entries (simap.ch tenders, and hits at the office's project addresses such as ISOS or hazard maps) are listed
 * with date, place and a link to the source; parts searched elsewhere
 * (Gebäuderegister, Grundstücke, Inventare) share one line of links that carry the search text.
 *
 * The entries are public data, shown unchanged and apart from the office's files, with the source's note.
 */
import { Link } from 'react-router-dom';
import type { DataGroup } from '../../api';
import { formatDate, formatNumber } from '../../format';

export function DataGroups({ groups, onOnly }: { groups: DataGroup[]; onOnly: (key: string) => void }) {
  if (groups.length === 0) return null;
  const feeds = groups.filter((g) => g.mode === 'feed' || g.mode === 'site');
  const links = groups.filter((g) => g.link);
  return (
    <div className="data-groups" aria-label="Daten aus Bund und Kantonen">
      {feeds.map((g) => (
        <section key={g.key} className="card data-group" aria-label={g.name}>
          <div className="data-group-head">
            <b>{g.name}</b>
            <span className="data-group-source">{g.module} · {g.source}</span>
            <span style={{ flex: 1 }} />
            {(g.mode === 'feed' || g.mode === 'site') && (
              <>
                <span className="mono data-group-count">{formatNumber(g.total)} Treffer</span>
                {g.total > g.items.length && (
                  <button type="button" className="link-reset data-group-more" onClick={() => onOnly(g.key)}>Alle zeigen</button>
                )}
              </>
            )}
          </div>
          {g.items.map((x) => (
            <div key={x.id} className="data-item">
              <div className="data-item-main">
                {x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.title}</a> : <span>{x.title}</span>}
                <span className="data-item-meta">
                  {x.project ? (
                    <>
                      {x.kind && `${x.kind} · `}
                      <Link to={`/projekte/${x.project.id}`}>{x.place}</Link>
                      {x.summary && ` · ${x.summary}`}
                    </>
                  ) : (
                    [x.kind, x.place, x.summary].filter(Boolean).join(' · ')
                  )}
                </span>
              </div>
              <span className="mono data-item-date">{x.published ? formatDate(x.published) : ''}</span>
            </div>
          ))}
          {g.note && <div className="data-group-note">{g.note}</div>}
        </section>
      ))}
      {/* Parts searched elsewhere: one line of links that carry the search text, not a card each. */}
      {links.length > 0 && (
        <section className="card data-links" aria-label="Auch suchen in">
          <span className="data-group-source">Auch suchen:</span>
          {links.map((g) => (
            <span key={g.key} title={`${g.name} · ${g.source}`}>
              {g.link!.external ? (
                <a href={g.link!.url} target="_blank" rel="noreferrer">{g.name} ↗</a>
              ) : (
                <Link to={g.link!.url}>{g.name}</Link>
              )}
            </span>
          ))}
        </section>
      )}
    </div>
  );
}
