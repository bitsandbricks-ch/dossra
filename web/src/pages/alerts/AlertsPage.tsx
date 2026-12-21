/**
 * /meldungen: the alert inbox. Open alerts first; "Alle" also shows those already done. An alert is marked done by
 * the project lead (project alerts) or an admin (office-wide alerts); the server checks who may.
 */
import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { formatAgo, formatDate } from '../../format';
import { listNorms, normLabel } from '../norms/api';
import { PageHead } from '../norms/NormStatus';
import { ALERT_KINDS, kindLabel, listAlerts, resolveAlert, type Alert } from './api';
import { AlertsTabs } from './AlertsTabs';

export function AlertsPage() {
  const [params, setParams] = useSearchParams();
  const showAll = params.get('ansicht') === 'alle';
  const kind = params.get('art');
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [norms, setNorms] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const setParam = (key: string, value: string | null) =>
    setParams((p) => {
      const next = new URLSearchParams(p);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });

  const load = useCallback(() => {
    listAlerts({ openOnly: !showAll, kind }).then(
      (a) => {
        setAlerts(a);
        setError(null);
      },
      (e: Error) => setError(e.message),
    );
  }, [showAll, kind]);

  useEffect(load, [load]);
  useEffect(() => {
    listNorms().then((all) => setNorms(Object.fromEntries(all.map((n) => [n.id, normLabel(n)]))), () => {});
  }, []);

  async function resolve(a: Alert) {
    setBusy(a.id);
    try {
      await resolveAlert(a.id);
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="reg">
      <PageHead label="Meldungen" title="Meldungen" />
      <AlertsTabs />
      <div className="search-meta">
        <span className="label">Zeigen</span>
        <button type="button" className={!showAll ? 'chip' : 'chip-add'} aria-pressed={!showAll} onClick={() => setParam('ansicht', null)}>
          Offen
        </button>
        <button type="button" className={showAll ? 'chip' : 'chip-add'} aria-pressed={showAll} onClick={() => setParam('ansicht', 'alle')}>
          Alle
        </button>
        <span className="label" style={{ marginLeft: 12 }}>Art</span>
        {Object.entries(ALERT_KINDS).map(([k, label]) => (
          <button key={k} type="button" className={kind === k ? 'chip' : 'chip-add'} aria-pressed={kind === k}
            onClick={() => setParam('art', kind === k ? null : k)}>
            {label}
          </button>
        ))}
      </div>

      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {alerts && alerts.length === 0 && (
        <div className="notice">
          <span className="label">{showAll ? 'Keine Meldungen' : 'Alles erledigt'}</span>
          <div>
            {showAll
              ? 'Es gibt noch keine Meldungen.'
              : 'Keine offenen Meldungen. Dossra meldet sich, wenn eine Norm ersetzt wird oder sich eine beobachtete Seite ändert.'}
          </div>
        </div>
      )}
      {alerts && alerts.length > 0 && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr>
                <th>Datum</th>
                <th>Art</th>
                <th>Meldung</th>
                <th>Bezug</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {alerts.map((a) => (
                <tr key={a.id} style={{ cursor: 'default', opacity: a.resolved ? 0.6 : 1 }}>
                  <td className="cell-mono" title={formatDate(a.created)}>
                    {formatAgo(a.created)}
                  </td>
                  <td>
                    <span className="tag" style={{ whiteSpace: 'nowrap' }}>{kindLabel(a.kind)}</span>
                  </td>
                  <td>
                    <div className="doc-name">{a.title}</div>
                    {a.body && <div className="snippet">{a.body}</div>}
                  </td>
                  <td style={{ whiteSpace: 'nowrap', fontSize: 13 }}>
                    {a.norm_id && (
                      <div>
                        <Link to={`/normen/${a.norm_id}`} className="mono">
                          {norms[a.norm_id] ?? 'Norm'}
                        </Link>
                      </div>
                    )}
                    {a.project_id && (
                      <div>
                        <Link to={`/projekte/${a.project_id}`}>Projekt</Link>
                      </div>
                    )}
                    {a.watch_id && (
                      <div>
                        <Link to="/meldungen/seiten">Beobachtete Seite</Link>
                      </div>
                    )}
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    {a.resolved ? (
                      <span className="cell-mono" style={{ color: 'var(--d-faint)' }}>
                        erledigt {formatDate(a.resolved)}
                      </span>
                    ) : (
                      <button type="button" className="open-button" disabled={busy === a.id} onClick={() => void resolve(a)}>
                        Erledigt
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
