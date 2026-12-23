/** Projekte: all projects this person may see, as a Planliste. Filter by text and status. */
import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { useFeatures } from '../../features';
import { listProjects, STATUS_LABEL, type ProjectStatus, type ProjectSummary } from './api';

const STATUSES: (ProjectStatus | '')[] = ['aktiv', 'abgeschlossen', 'archiviert', ''];

export function ProjectListPage() {
  const me = useMe();
  // Named by the office's preset: Projekte, Mandanten, Liegenschaften, Aufträge (System › Funktionen).
  const { labels } = useFeatures();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const status = params.get('status') ?? 'aktiv';
  // Typ filter (Idee 22): only shown when more than one type is in the list. Filtered here, not on the server, so the
  // chips can show every type in use.
  const typ = params.get('typ') ?? '';
  const [rows, setRows] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      listProjects({ q, status }).then(
        (r) => alive && (setRows(r), setError(null)),
        (e) => alive && setError(e instanceof ApiError ? e.message : 'Projekte konnten nicht geladen werden.'),
      );
    }, 200);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q, status]);

  function setParam(key: string, value: string) {
    const next = new URLSearchParams(params);
    next.set(key, value);
    setParams(next, { replace: true });
  }

  const typesInUse = rows ? [...new Map(rows.map((r) => [r.type, r.type_label])).entries()] : [];
  const shown = rows && typ ? rows.filter((r) => r.type === typ) : rows;

  return (
    <div className="pj">
      <div className="search-head">
        <div className="row">
          <span className="label">{labels.projects}</span>
          {isAdmin(me) && (
            <Link to="/projekte/neu" className="open-button">
              {labels.new_project}
            </Link>
          )}
        </div>
        <input className="search-input" placeholder="Nummer, Name oder Ort" value={q} aria-label={`${labels.projects} filtern`}
          onChange={(e) => setParam('q', e.currentTarget.value)} />
        <div className="search-meta">
          {STATUSES.map((s) => (
            <button key={s || 'alle'} type="button" className={status === s ? 'chip' : 'chip-add'} aria-pressed={status === s}
              onClick={() => setParam('status', s)}>
              {s ? STATUS_LABEL[s] : 'Alle'}
            </button>
          ))}
          {(typesInUse.length > 1 || typ) && (
            <>
              <span aria-hidden="true">·</span>
              {[['', 'Alle Typen'], ...typesInUse].map(([t, label]) => (
                <button key={t || 'alle-typen'} type="button" className={typ === t ? 'chip' : 'chip-add'} aria-pressed={typ === t}
                  onClick={() => setParam('typ', t)}>
                  {label}
                </button>
              ))}
            </>
          )}
          {shown && (
            <span>
              <b>{shown.length}</b> {shown.length === 1 ? labels.project : labels.projects}
            </span>
          )}
        </div>
      </div>

      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}

      {shown && shown.length === 0 && !error && (
        <div className="notice">
          <span className="label">Keine {labels.projects}</span>
          <div>{q ? `Nichts passt zu «${q}».` : `Hier gibt es noch keine ${labels.projects}.`}</div>
        </div>
      )}

      {shown && shown.length > 0 && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr>
                <th>Nr.</th>
                <th>Projekt</th>
                <th>Ort</th>
                <th>Phase</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id} onClick={() => navigate(`/projekte/${p.id}`)}>
                  <td className="pnr">{p.number}</td>
                  <td>
                    <Link to={`/projekte/${p.id}`} className="doc-name" style={{ color: 'inherit', textDecoration: 'none' }}
                      onClick={(e) => e.stopPropagation()}>
                      {p.name}
                    </Link>
                    {p.visibility === 'mitglieder' && <span className="ext">nur Mitglieder</span>}
                    {typesInUse.length > 1 && <span className="pj-type">{p.type_label}</span>}
                    {p.tags.length > 0 && (
                      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 4 }}>
                        {p.tags.map((t) => (
                          <span key={t} className="tag">
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                  </td>
                  <td>{[p.municipality, p.canton].filter(Boolean).join(' ')}</td>
                  <td>{p.phase}</td>
                  <td className="cell-mono">{STATUS_LABEL[p.status] ?? p.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
