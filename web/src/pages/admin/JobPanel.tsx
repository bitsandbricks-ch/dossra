/**
 * One job on the Aufgaben page, in two sizes (boards "Idee 4" and "Idee 4c"):
 *
 * - JobPanel: the side panel beside the list (520 px), with "Ganze Seite" to open the job on its own page.
 * - JobPage (JobPage.tsx): /admin/aufgaben/<id>, the same job with all facts and the log in full height.
 *
 * Both use the pieces below: useJob (loads the job and refreshes every 3 seconds while it is not finished), Steps,
 * JobActions and JobLog (filter Alles / Hinweise / Fehler; the page adds a search field and an attempt column).
 */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { cancelJob, getJob, jobLogUrl, retryJob, type JobDetail, type JobLogLine } from './api';
import { ErrorBox, Loading, Segments, StateChip, useLoad } from './common';
import { formatSeconds, formatWhen, stateLabel, TASK_NEXT, TASK_STEPS, taskName } from './tasks';

const LEVEL_TEXT: Record<string, string> = { info: 'INFO', warning: 'WARN', error: 'FEHLER' };

export const isActive = (j: JobDetail) => j.status === 'queued' || j.status === 'running';

/** Loads one job and reloads it every 3 seconds until it has ended. */
export function useJob(id: string) {
  const job = useLoad(() => getJob(id), [id]);
  const { reload } = job;
  const active = job.data ? isActive(job.data) : true;
  useEffect(() => {
    if (!active) return;
    const t = window.setInterval(reload, 3000);
    return () => window.clearInterval(t);
  }, [reload, active]);
  return job;
}

/** Seconds the job ran (or has run so far); null before it started. */
export function jobSeconds(j: JobDetail, now = Date.now()): number | null {
  if (!j.started) return null;
  const end = j.finished ? new Date(j.finished).getTime() : now;
  return (end - new Date(j.started).getTime()) / 1000;
}

export function JobPanel({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const job = useJob(id);
  const { reload } = job;
  return (
    <aside className="job-panel" aria-label="Auftrag">
      <ErrorBox message={job.error} />
      {!job.data && !job.error && <Loading />}
      {job.data && <PanelBody job={job.data} onClose={onClose} onChanged={() => (reload(), onChanged())} />}
    </aside>
  );
}

function PanelBody({ job: j, onClose, onChanged }: { job: JobDetail; onClose: () => void; onChanged: () => void }) {
  const st = stateLabel(j.state, j.run_after);
  const took = jobSeconds(j);
  return (
    <>
      <div className="job-panel-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="title">{taskName(j.kind)}</div>
          <div className="sub">{[j.target, `Auftrag ${j.id.slice(0, 8)}`].filter(Boolean).join(' · ')}</div>
        </div>
        <StateChip label={st.label} tone={st.tone} />
        <Link className="expand-button" to={`/admin/aufgaben/${j.id}`} title="Als ganze Seite öffnen">
          <ExpandIcon />Ganze Seite
        </Link>
        <button type="button" className="icon-button" aria-label="Schliessen" onClick={onClose}>×</button>
      </div>

      <Steps job={j} />

      <div className="job-facts">
        <div><div className="label">Gestartet</div>{j.started ? `${formatWhen(j.started)} · ${j.by}` : `noch nicht · ${j.by}`}</div>
        <div><div className="label">{j.finished ? 'Dauer' : 'Dauer bisher'}</div>{took !== null ? formatSeconds(took) : '–'}</div>
        <div><div className="label">Versuch</div>{Math.max(j.attempts, 1)} von {j.max_attempts}</div>
        <div><div className="label">Danach</div>{TASK_NEXT[j.kind] ?? '–'}</div>
      </div>

      <JobLog lines={j.log} />
      <JobActions job={j} onChanged={onChanged} />
    </>
  );
}

function ExpandIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
      <path d="M9.5 2.5h4v4M13.5 2.5 8.5 7.5M6.5 3.5h-3v9h9v-3" />
    </svg>
  );
}

/** Abbrechen while it runs or waits, Erneut versuchen once it ended badly, and the log as a text file. */
export function JobActions({ job: j, onChanged }: { job: JobDetail; onChanged: () => void }) {
  return (
    <div className="admin-actions">
      {isActive(j) && (
        <button type="button" className="danger-button" onClick={async () => (await cancelJob(j.id), onChanged())}>Abbrechen</button>
      )}
      {(j.status === 'dead' || j.status === 'cancelled' || j.status === 'merged') && (
        <button type="button" className="open-button" onClick={async () => (await retryJob(j.id), onChanged())}>Erneut versuchen</button>
      )}
      <span style={{ flex: 1 }} />
      <a className="plain-button" href={jobLogUrl(j.id)} download>Protokoll herunterladen</a>
    </div>
  );
}

/** Steps the job has reached (from the server), then the ones of its kind still to come. */
export function Steps({ job }: { job: JobDetail }) {
  const reached = job.steps;
  const names = new Set(reached.map((s) => s.name));
  const upcoming = isActive(job) ? (TASK_STEPS[job.kind] ?? []).filter((n) => !names.has(n)) : [];
  if (reached.length + upcoming.length === 0) return null;
  const pct = jobPercent(job);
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

export const jobPercent = (j: JobDetail) => (j.total ? Math.round(((j.done ?? 0) / j.total) * 100) : null);

const isOk = (l: JobLogLine) => l.event === 'succeeded' || l.event === 'ok';

/** Lines kept by a filter: all, hints (warnings and errors) or errors only. */
export function filterLog(lines: JobLogLine[], filter: string, query = ''): JobLogLine[] {
  const q = query.trim().toLowerCase();
  return lines.filter((l) => (filter === 'all' || (filter === 'hints' ? l.level !== 'info' : l.level === 'error'))
    && (!q || l.message.toLowerCase().includes(q)));
}

/**
 * The log with its filter. `full` (the job page) adds the line counts to the filter, a search field, an attempt
 * column, and lets the log grow with the page instead of scrolling in a short box.
 */
export function JobLog({ lines, full = false }: { lines: JobLogLine[]; full?: boolean }) {
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const shown = filterLog(lines, filter, query);
  const count = (f: string) => (full ? ` ${filterLog(lines, f).length}` : '');
  const filters = [
    { value: 'all', label: `Alles${count('all')}` },
    { value: 'hints', label: `Hinweise${count('hints')}` },
    { value: 'errors', label: `Fehler${count('errors')}` },
  ];
  return (
    <div>
      <div className="job-log-head">
        <span className="label">Protokoll</span>
        {full && <span className="sub">{lines.length === 1 ? '1 Zeile' : `${lines.length} Zeilen`}</span>}
        <span style={{ flex: 1 }} />
        {full && (
          <input
            type="search" className="job-log-search" placeholder="Im Protokoll suchen" aria-label="Im Protokoll suchen"
            value={query} onChange={(e) => setQuery(e.target.value)}
          />
        )}
        <Segments items={filters} value={filter} onChange={setFilter} label="Protokoll filtern" />
      </div>
      <div className={`job-log${full ? ' full' : ''}`}>
        {shown.length === 0 && <div className="sub">{query ? 'Keine Zeile passt zur Suche.' : 'Keine Einträge.'}</div>}
        {shown.map((l, i) => <LogLine key={i} line={l} attempt={full} />)}
      </div>
    </div>
  );
}

function LogLine({ line, attempt }: { line: JobLogLine; attempt: boolean }) {
  const ok = isOk(line);
  const level = ok ? 'OK' : LEVEL_TEXT[line.level];
  const d = new Date(line.ts);
  const time = d.toLocaleTimeString('de-CH', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  return (
    <div className="job-log-line">
      <span className="ts">{time}</span>
      {attempt && <span className="att" title={`Versuch ${line.attempt}`}>#{line.attempt}</span>}
      <span className={`lvl ${ok ? 'ok' : line.level}`}>{level}</span>
      <span className="msg">{line.message}</span>
    </div>
  );
}
