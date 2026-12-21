/**
 * /admin/auftraege: the job queue (reading sources, OCR, index, norm checks). Refreshes every 10 seconds.
 * A job that fails is retried (status queued, with the last error shown) until it gives up (dead).
 */
import { SegmentedControl } from '@mantine/core';
import { useEffect, useState } from 'react';
import { formatAgo } from '../../format';
import { cancelJob, listJobs } from './api';
import { AdminTabs, ErrorBox, JOB_KIND, JOB_STATUS, Loading, useLoad } from './common';

const FILTERS = [
  { value: '', label: 'Alle' },
  { value: 'queued', label: 'Wartet' },
  { value: 'running', label: 'Läuft' },
  { value: 'dead', label: 'Fehlgeschlagen' },
  { value: 'succeeded', label: 'Fertig' },
  { value: 'cancelled', label: 'Abgebrochen' },
];

export function JobsPage() {
  const [status, setStatus] = useState('');
  const jobs = useLoad(() => listJobs(status || undefined), [status]);
  const { reload } = jobs;

  useEffect(() => {
    const t = window.setInterval(reload, 10_000);
    return () => window.clearInterval(t);
  }, [reload]);

  return (
    <>
      <AdminTabs />
      <div className="admin-actions" style={{ justifyContent: 'space-between' }}>
        <SegmentedControl data={FILTERS} value={status} onChange={setStatus} size="xs" radius={0} />
        <button type="button" className="open-button" onClick={reload}>Aktualisieren</button>
      </div>
      <ErrorBox message={jobs.error} />
      {!jobs.data && !jobs.error && <Loading />}
      {jobs.data && jobs.data.length === 0 && <div className="notice"><span className="label">Keine Aufträge</span></div>}
      {jobs.data && jobs.data.length > 0 && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead><tr><th>Auftrag</th><th>Status</th><th>Versuche</th><th>Erstellt</th><th>Fertig</th><th /></tr></thead>
            <tbody>
              {jobs.data.map((j) => (
                <tr key={j.id} className="static">
                  <td>
                    <div className="doc-name">{JOB_KIND[j.kind] ?? j.kind}</div>
                    <div className="path">{j.kind}</div>
                    {j.error && <div className="snippet" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 13 }}>{j.error}</div>}
                  </td>
                  <td>{JOB_STATUS[j.status] ?? j.status}</td>
                  <td className="cell-mono">{j.attempts}</td>
                  <td className="cell-mono">{formatAgo(j.created)}</td>
                  <td className="cell-mono">{j.finished ? formatAgo(j.finished) : '–'}</td>
                  <td style={{ textAlign: 'right' }}>
                    {(j.status === 'queued' || j.status === 'running') && (
                      <button type="button" className="open-button" onClick={async () => {
                        await cancelJob(j.id);
                        reload();
                      }}>Abbrechen</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
