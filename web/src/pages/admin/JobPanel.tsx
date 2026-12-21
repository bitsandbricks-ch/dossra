/**
 * The side panel of the Aufgaben page: one job with its steps, times, attempts, what comes next, and its log
 * (filter: Alles, Hinweise, Fehler). Refreshes every 3 seconds while the job is not finished.
 */
import { useEffect, useState } from 'react';
import { cancelJob, getJob, jobLogUrl, retryJob, type JobDetail, type JobLogLine } from './api';
import { ErrorBox, Loading, Segments, StateChip, useLoad } from './common';
import { formatSeconds, formatWhen, stateLabel, TASK_NEXT, TASK_STEPS, taskName } from './tasks';

const LOG_FILTERS = [
  { value: 'all', label: 'Alles' },
  { value: 'hints', label: 'Hinweise' },
  { value: 'errors', label: 'Fehler' },
];

const LEVEL_TEXT: Record<string, string> = { info: 'INFO', warning: 'WARN', error: 'FEHLER' };

export function JobPanel({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const job = useLoad(() => getJob(id), [id]);
  const { reload } = job;
  const active = job.data ? job.data.status === 'queued' || job.data.status === 'running' : true;

  useEffect(() => {
    if (!active) return;
    const t = window.setInterval(reload, 3000);
    return () => window.clearInterval(t);
  }, [reload, active]);

  return (
    <aside className="job-panel" aria-label="Auftrag">
      <ErrorBox message={job.error} />
      {!job.data && !job.error && <Loading />}
      {job.data && <PanelBody job={job.data} onClose={onClose} onChanged={() => (reload(), onChanged())} />}
    </aside>
  );
}

function PanelBody({ job: j, onClose, onChanged }: { job: JobDetail; onClose: () => void; onChanged: () => void }) {
  const [filter, setFilter] = useState('all');
  const st = stateLabel(j.state, j.run_after);
  const now = Date.now();
  const end = j.finished ? new Date(j.finished).getTime() : now;
  const took = j.started ? (end - new Date(j.started).getTime()) / 1000 : null;
  const log = j.log.filter((l) => filter === 'all' || (filter === 'hints' ? l.level !== 'info' : l.level === 'error'));

  return (
    <>
      <div className="job-panel-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="title">{taskName(j.kind)}</div>
          <div className="sub">{[j.target, `Auftrag ${j.id.slice(0, 8)}`].filter(Boolean).join(' · ')}</div>
        </div>
        <StateChip label={st.label} tone={st.tone} />
        <button type="button" className="icon-button" aria-label="Schliessen" onClick={onClose}>×</button>
      </div>

      <Steps job={j} />

      <div className="job-facts">
        <div><div className="label">Gestartet</div>{j.started ? `${formatWhen(j.started)} · ${j.by}` : `noch nicht · ${j.by}`}</div>
        <div><div className="label">{j.finished ? 'Dauer' : 'Dauer bisher'}</div>{took !== null ? formatSeconds(took) : '–'}</div>
        <div><div className="label">Versuch</div>{Math.max(j.attempts, 1)} von {j.max_attempts}</div>
        <div><div className="label">Danach</div>{TASK_NEXT[j.kind] ?? '–'}</div>
      </div>

      <div>
        <div className="job-log-head">
          <span className="label">Protokoll</span>
          <span style={{ flex: 1 }} />
          <Segments items={LOG_FILTERS} value={filter} onChange={setFilter} label="Protokoll filtern" />
        </div>
        <div className="job-log">
          {log.length === 0 && <div className="sub">Keine Einträge.</div>}
          {log.map((l, i) => <LogLine key={i} line={l} />)}
        </div>
      </div>

      <div className="admin-actions">
        {(j.status === 'queued' || j.status === 'running') && (
          <button type="button" className="danger-button" onClick={async () => (await cancelJob(j.id), onChanged())}>Abbrechen</button>
        )}
        {(j.status === 'dead' || j.status === 'cancelled' || j.status === 'merged') && (
          <button type="button" className="open-button" onClick={async () => (await retryJob(j.id), onChanged())}>Erneut versuchen</button>
        )}
        <span style={{ flex: 1 }} />
        <a className="plain-button" href={jobLogUrl(j.id)} download>Protokoll herunterladen</a>
      </div>
    </>
  );
}

/** Steps the job has reached (from the server), then the ones of its kind still to come. */
function Steps({ job }: { job: JobDetail }) {
  const reached = job.steps;
  const names = new Set(reached.map((s) => s.name));
  const upcoming = job.status === 'queued' || job.status === 'running'
    ? (TASK_STEPS[job.kind] ?? []).filter((n) => !names.has(n)) : [];
  if (reached.length + upcoming.length === 0) return null;
  const pct = job.total ? Math.round(((job.done ?? 0) / job.total) * 100) : null;
  return (
    <ol className="job-steps">
      {reached.map((s, i) => (
        <li key={s.name} className={s.state}>
          <span className="mark" aria-hidden="true">{s.state === 'done' ? '✓' : s.state === 'failed' ? '!' : i + 1}</span>
          {s.name}{s.state === 'running' && pct !== null ? `, ${pct} %` : ''}
          <span className="visually-hidden">{s.state === 'done' ? ' (erledigt)' : s.state === 'failed' ? ' (fehlgeschlagen)' : ' (läuft)'}</span>
        </li>
      ))}
      {upcoming.map((n, i) => (
        <li key={n} className="todo"><span className="mark" aria-hidden="true">{reached.length + i + 1}</span>{n}</li>
      ))}
    </ol>
  );
}

function LogLine({ line }: { line: JobLogLine }) {
  const ok = line.event === 'succeeded' || line.event === 'ok';
  const level = ok ? 'OK' : LEVEL_TEXT[line.level];
  const d = new Date(line.ts);
  const time = d.toLocaleTimeString('de-CH', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  return (
    <div className="job-log-line">
      <span className="ts">{time}</span>
      <span className={`lvl ${ok ? 'ok' : line.level}`}>{level}</span>
      <span className="msg">{line.message}</span>
    </div>
  );
}
