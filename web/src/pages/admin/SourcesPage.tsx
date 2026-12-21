/** /admin/quellen: every file source with its state, and /admin/quellen/neu to add one on the fly. */
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { formatAgo, formatNumber } from '../../format';
import { createSource, listGroups, listProviders, listSources, type Provider } from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';
import { SourceForm } from './SourceForm';

export function SourcesPage() {
  const { data, error } = useLoad(listSources);
  const navigate = useNavigate();
  return (
    <>
      <AdminTabs />
      <ErrorBox message={error} />
      <div className="admin-actions" style={{ justifyContent: 'space-between' }}>
        <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>
          Dossra liest jede Quelle mit einem eigenen, schreibgeschützten Konto. Am Container muss nichts geändert werden.
        </div>
        <Link to="/admin/quellen/neu" className="primary-button" style={{ display: 'inline-flex', alignItems: 'center', textDecoration: 'none' }}>
          Quelle hinzufügen
        </Link>
      </div>
      {!data && !error && <Loading />}
      {data && data.length === 0 && (
        <div className="notice">
          <span className="label">Noch keine Quelle</span>
          <div>Füge die NAS-Freigabe hinzu, damit Dossra die Dateien lesen kann.</div>
        </div>
      )}
      {data && data.length > 0 && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr>
                <th>Name</th>
                <th>Anschluss</th>
                <th>Dateien</th>
                <th>Nicht lesbar</th>
                <th>Gelesen</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data.map((s) => (
                <tr key={s.id} onClick={() => navigate(`/admin/quellen/${s.id}`)}>
                  <td>
                    <Link to={`/admin/quellen/${s.id}`} className="doc-name" style={{ color: 'var(--d-ink)', textDecoration: 'none' }}>{s.name}</Link>
                    {!s.enabled && <span className="ext">aus</span>}
                  </td>
                  <td>{s.provider}</td>
                  <td className="cell-mono">{formatNumber(s.indexed)} / {formatNumber(s.files)}</td>
                  <td className="cell-mono">{s.errors ? formatNumber(s.errors) : '–'}</td>
                  <td className="cell-mono">{s.last_sync ? formatAgo(s.last_sync) : 'noch nie'}</td>
                  <td style={{ fontSize: 13 }}>{s.status ?? '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export function NewSourcePage() {
  const providers = useLoad(listProviders);
  const groups = useLoad(listGroups);
  const [picked, setPicked] = useState<Provider | null>(null);
  const navigate = useNavigate();

  return (
    <>
      <AdminTabs />
      <ErrorBox message={providers.error} />
      <div className="admin-panel">
        <div className="admin-panel-head">
          <span className="label">1 · Anschluss wählen</span>
        </div>
        <div className="admin-panel-body">
          {!providers.data && !providers.error && <Loading />}
          {providers.data?.map((p) => (
            <button key={p.id} type="button" className={`admin-provider${picked?.id === p.id ? ' selected' : ''}`}
              onClick={() => setPicked(p)} aria-pressed={picked?.id === p.id}>
              <div style={{ fontWeight: 600 }}>{p.name}</div>
              <div style={{ fontSize: 13, color: 'var(--d-muted)' }}>{p.description}</div>
            </button>
          ))}
        </div>
      </div>
      {picked && (
        <div className="admin-panel fade">
          <div className="admin-panel-head">
            <span className="label">2 · Verbindung · {picked.name}</span>
          </div>
          <SourceForm key={picked.id} provider={picked} groups={groups.data ?? []} submitLabel="Quelle speichern"
            onSubmit={async (input) => {
              const s = await createSource(input);
              navigate(`/admin/quellen/${s.id}`);
            }} />
        </div>
      )}
    </>
  );
}
