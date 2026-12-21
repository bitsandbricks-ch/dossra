/** /admin: the state of the system at a glance (index, queue, sources) and the index rebuild. */
import { Modal } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { formatAgo, formatNumber } from '../../format';
import { listSources, rebuildIndex, systemStatus } from './api';
import { AdminTabs, ErrorBox, JOB_STATUS, Loading, useLoad } from './common';

export function AdminHome() {
  const status = useLoad(systemStatus);
  const sources = useLoad(listSources);
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  return (
    <>
      <AdminTabs />
      <ErrorBox message={status.error ?? sources.error} />
      {(!status.data || !sources.data) && !status.error && <Loading />}
      {status.data && sources.data && (
        <div className="schild">
          <div className="schild-head"><span className="label">Systemstand</span></div>
          <div className="schild-grid admin-stats">
            <div><div className="label">Quellen</div><div className="value mono">{sources.data.length}</div></div>
            <div>
              <div className="label">Dateien gelesen</div>
              <div className="value mono">{formatNumber(status.data.files.indexed)} / {formatNumber(status.data.files.total)}</div>
              <div style={{ fontSize: 12 }}>
                {status.data.files.pending > 0 && `${formatNumber(status.data.files.pending)} in Arbeit · `}
                {formatNumber(status.data.index_docs)} Einträge im Index (Seiten, Folien, Normen)
              </div>
            </div>
            <div><div className="label">Nicht lesbar</div><div className="value mono">{formatNumber(status.data.files.error)}</div></div>
            <div>
              <div className="label">Aufträge</div>
              <div className="value mono" style={{ fontSize: 13 }}>
                {Object.entries(status.data.jobs).map(([k, v]) => `${JOB_STATUS[k] ?? k} ${formatNumber(v)}`).join(' · ') || '–'}
              </div>
            </div>
          </div>
          <div className="schild-body">
            {sources.data.length === 0 ? (
              <div>Noch keine Quelle. <Link to="/admin/quellen/neu">NAS-Freigabe hinzufügen</Link></div>
            ) : (
              sources.data.map((s) => (
                <div key={s.id} style={{ display: 'flex', gap: 12, justifyContent: 'space-between' }}>
                  <Link to={`/admin/quellen/${s.id}`}>{s.name}</Link>
                  <span className="cell-mono">{s.last_sync ? `gelesen ${formatAgo(s.last_sync)}` : 'noch nie gelesen'}</span>
                </div>
              ))
            )}
            <div className="admin-actions" style={{ marginTop: 8 }}>
              <button type="button" className="open-button" onClick={() => setConfirm(true)}>Index neu aufbauen</button>
              {message && <span role="status" style={{ fontSize: 13 }}>{message}</span>}
            </div>
          </div>
        </div>
      )}
      <Modal radius="lg" opened={confirm} onClose={() => setConfirm(false)} title="Index neu aufbauen?" centered>
        <p style={{ marginTop: 0 }}>
          Dossra baut den Suchindex aus den gespeicherten Texten neu auf. Die Dateien werden nicht nochmals gelesen.
          Während des Aufbaus kann die Suche unvollständig sein.
        </p>
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={async () => {
            const r = await rebuildIndex();
            setConfirm(false);
            setMessage(r.queued ? 'Aufbau gestartet.' : 'Läuft schon.');
          }}>Neu aufbauen</button>
          <button type="button" className="open-button" onClick={() => setConfirm(false)}>Abbrechen</button>
        </div>
      </Modal>
    </>
  );
}
