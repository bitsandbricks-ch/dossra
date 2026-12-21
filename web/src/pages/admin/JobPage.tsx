/**
 * /admin/aufgaben/:id: one job as a full page (board "Idee 4c"), opened with "Ganze Seite" in the side panel.
 * The head shows status, progress and actions; on the left the steps and every fact; on the right the log in full
 * height with search, filter counts and the attempt of each line. Refreshes every 3 seconds while the job runs.
 */
import type { ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { formatNumber } from '../../format';
import type { JobDetail } from './api';
import { AdminTabs, ErrorBox, Loading, StateChip } from './common';
import { JobActions, JobLog, jobPercent, jobSeconds, Steps, useJob } from './JobPanel';
import { formatSeconds, formatWhen, stateLabel, TASK_NEXT, taskName } from './tasks';

export function JobPage() {
  const { id = '' } = useParams();
  const job = useJob(id);
  return (
    <div className="job-page">
      <AdminTabs />
      <nav className="job-crumbs" aria-label="Pfad">
        <Link to={`/admin/aufgaben?auftrag=${id}`}>← Aufgaben</Link>
        {job.data && <><span aria-hidden="true">›</span><span>{taskName(job.data.kind)}</span></>}
      </nav>
      <ErrorBox message={job.error} />
      {!job.data && !job.error && <Loading />}
      {job.data && <JobBody job={job.data} onChanged={job.reload} />}
    </div>
  );
}

function JobBody({ job: j, onChanged }: { job: JobDetail; onChanged: () => void }) {
  const st = stateLabel(j.state, j.run_after);
  const took = jobSeconds(j);
  const pct = jobPercent(j);
  const errors = j.log.filter((l) => l.level === 'error').length;
  return (
    <>
      <section className="schild job-page-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="job-page-title">
            <h1>{taskName(j.kind)}</h1>
            <StateChip label={st.label} tone={st.tone} />
          </div>
          <div className="sub">
            {[j.target, `Auftrag ${j.id.slice(0, 8)}`].filter(Boolean).join(' · ')}
            {j.source_id && <> · <Link to={`/admin/quellen/${j.source_id}`}>Datenquelle öffnen</Link></>}
          </div>
          {(j.stand || pct !== null) && (
            <div className="job-page-progress">
              {j.stand}
              {j.total ? ` · ${formatNumber(j.done ?? 0)} von ${formatNumber(j.total)}` : ''}
              {pct !== null && <><div className="bar"><div style={{ width: `${pct}%` }} /></div>{pct} %</>}
            </div>
          )}
        </div>
        <JobActions job={j} onChanged={onChanged} />
      </section>

      {j.error && <div role="alert" className="job-page-error"><b>Fehler:</b> {j.error}</div>}

      <div className="job-page-grid">
        <div className="job-page-side">
          {j.steps.length > 0 || j.status === 'queued' || j.status === 'running' ? (
            <section className="schild job-page-card">
              <div className="label">Schritte</div>
              <Steps job={j} />
            </section>
          ) : null}
          <dl className="schild job-page-facts">
            <Fact label="Erstellt">{`${formatWhen(j.created)} · ${j.by}`}</Fact>
            <Fact label="Gestartet">{j.started ? formatWhen(j.started) : 'noch nicht'}</Fact>
            {j.finished && <Fact label="Beendet">{formatWhen(j.finished)}</Fact>}
            <Fact label={j.finished ? 'Dauer' : 'Dauer bisher'}>{took !== null ? formatSeconds(took) : '–'}</Fact>
            <Fact label="Versuch">{`${Math.max(j.attempts, 1)} von ${j.max_attempts}`}</Fact>
            {j.merged > 0 && <Fact label="Zusammengelegt">{j.merged === 1 ? '1 weitere Anfrage' : `${j.merged} weitere Anfragen`}</Fact>}
            <Fact label="Hinweise">{`${j.warnings === 1 ? '1 Hinweis' : `${formatNumber(j.warnings)} Hinweise`} · ${errors === 1 ? '1 Fehler' : `${errors} Fehler`}`}</Fact>
            <Fact label="Danach">{TASK_NEXT[j.kind] ?? '–'}</Fact>
          </dl>
        </div>
        <section className="schild job-page-card">
          <JobLog lines={j.log} full />
          {(j.status === 'queued' || j.status === 'running') && (
            <div className="sub">Aktualisiert alle 3 Sekunden, solange der Auftrag läuft. Neue Zeilen erscheinen unten.</div>
          )}
        </section>
      </div>
    </>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt className="label">{label}</dt><dd>{children}</dd></div>;
}
