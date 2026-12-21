/**
 * /admin/aufgaben: everything Dossra does in the background, in one place (board "Idee 4"). Three views:
 *
 * - Jetzt: running and waiting jobs, then those that ended in the last 24 hours. Refreshes every 3 seconds.
 * - Verlauf: jobs that ended, filterable by outcome.
 * - Zeitplan: when each task runs by itself (weekdays + time in Swiss time, or every N minutes).
 *
 * Clicking a job opens the side panel (JobPanel) with its steps, times and log. The rule against doubles is the
 * server's (docs/jobs.md): per task and source at most one runs and one waits; later requests merge into the waiting one.
 */
import { Menu } from '@mantine/core';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { formatNumber } from '../../format';
import { listJobs, listSchedules, rebuildIndex, retryJob, runSchedule, type Job } from './api';
import { AdminTabs, ErrorBox, Loading, Segments, StateChip, useLoad } from './common';
import { JobPanel } from './JobPanel';
import { ScheduleTab } from './ScheduleTab';
import { formatSince, formatWhen, stateLabel, taskName } from './tasks';

const VIEWS = [
  { value: 'jetzt', label: 'Jetzt' },
  { value: 'verlauf', label: 'Verlauf' },
  { value: 'zeitplan', label: 'Zeitplan' },
];

const HISTORY_FILTERS = [
  { value: '', label: 'Alle' },
  { value: 'succeeded', label: 'Fertig' },
  { value: 'dead', label: 'Fehlgeschlagen' },
  { value: 'cancelled', label: 'Abgebrochen' },
  { value: 'merged', label: 'Zusammengelegt' },
];

export function TasksPage() {
  const [params, setParams] = useSearchParams();
  const view = params.get('ansicht') ?? 'jetzt';
  const selected = params.get('auftrag');
  const [message, setMessage] = useState<string | null>(null);
  const [changed, setChanged] = useState(0); // the panel retried or cancelled a job: reload the list

  function set(next: Record<string, string | null>) {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    setParams(p, { replace: true });
  }

  const panel = view !== 'zeitplan' && selected;
  // The side panel runs the full height on the right, beside the title row too (board "Idee 4").
  return (
    <div className={`tasks-page${panel ? ' with-panel' : ''}`}>
      <div className="tasks-main">
        <AdminTabs />
        <div className="tasks-head">
          <Segments items={VIEWS} value={view} onChange={(v) => set({ ansicht: v === 'jetzt' ? null : v, auftrag: null })} label="Ansicht" />
          <span style={{ flex: 1 }} />
          <StartMenu onStarted={setMessage} />
        </div>
        {message && <div role="status" className="tasks-message">{message}</div>}
        {view === 'zeitplan' ? (
          <ScheduleTab />
        ) : (
          <JobsView history={view === 'verlauf'} selected={selected} onSelect={(id) => set({ auftrag: id })} changed={changed} />
        )}
      </div>
      {panel && <JobPanel id={selected} onClose={() => set({ auftrag: null })} onChanged={() => setChanged((n) => n + 1)} />}
    </div>
  );
}

/** "Aufgabe starten ▾": every schedule's task, plus the index rebuild. */
function StartMenu({ onStarted }: { onStarted: (m: string) => void }) {
  const schedules = useLoad(listSchedules);
  return (
    <Menu position="bottom-end" radius="md" shadow="sm">
      <Menu.Target>
        <button type="button" className="open-button">Aufgabe starten ▾</button>
      </Menu.Target>
      <Menu.Dropdown>
        {(schedules.data ?? []).map((x) => (
          <Menu.Item key={x.id} onClick={async () => {
            const r = await runSchedule(x.id);
            onStarted(r.queued ? `«${x.label}» gestartet.` : `«${x.label}» wartet schon: die Anfrage wurde zusammengelegt.`);
          }}>{x.label}</Menu.Item>
        ))}
        <Menu.Divider />
        <Menu.Item onClick={async () => {
          const r = await rebuildIndex();
          onStarted(r.queued ? 'Suchindex wird neu aufgebaut.' : 'Der Neuaufbau wartet schon: die Anfrage wurde zusammengelegt.');
        }}>Suchindex neu aufbauen</Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}

function JobsView({ history, selected, onSelect, changed }: {
  history: boolean; selected: string | null; onSelect: (id: string | null) => void; changed: number;
}) {
  const [filter, setFilter] = useState('');
  const jobs = useLoad(() => listJobs(history ? 'history' : 'now', filter || undefined), [history, filter, changed]);
  const { reload } = jobs;

  useEffect(() => {
    const t = window.setInterval(reload, 3000);
    return () => window.clearInterval(t);
  }, [reload]);

  const counts = jobs.data?.counts;
  return (
    <div className="tasks-list">
        {history ? (
          <Segments items={HISTORY_FILTERS} value={filter} onChange={setFilter} label="Ergebnis" />
        ) : (
          <>
            <div className="tasks-chips">
              <StateChip label="Läuft" tone="blue" count={counts?.running ?? 0} />
              <StateChip label="Wartet" tone="grey" count={counts?.waiting ?? 0} />
              {!!counts?.retry && <StateChip label="Neuer Versuch" tone="amber" count={counts.retry} />}
              {!!counts?.dead && <StateChip label="Fehlgeschlagen" tone="red" count={counts.dead} />}
              <span style={{ flex: 1 }} />
              <span className="tasks-live">aktualisiert live</span>
            </div>
            <section className="card tasks-rule">
              <b>Gleiche Aufgaben laufen nie doppelt.</b> Gleich heisst: gleiche Aufgabe für dieselbe Quelle. Läuft sie
              schon, wartet eine neue Anfrage dahinter. Wartet schon eine, wird die neue mit ihr zusammengelegt. So steht
              pro Aufgabe und Quelle höchstens <b>1 läuft + 1 wartet</b> in der Liste. Der Suchindex-Neuaufbau hält alle
              anderen Index-Aufgaben an, bis er fertig ist.
            </section>
          </>
        )}
        <ErrorBox message={jobs.error} />
        {!jobs.data && !jobs.error && <Loading />}
        {jobs.data && jobs.data.jobs.length === 0 && (
          <div className="notice"><span className="label">{history ? 'Noch nichts erledigt' : 'Gerade nichts zu tun'}</span></div>
        )}
        {jobs.data && jobs.data.jobs.length > 0 && (
          <div className="planliste-wrap">
            <table className="planliste">
              <thead><tr><th>Aufgabe</th><th>Status</th><th>{history ? 'Ergebnis' : 'Stand'}</th><th>{history ? 'Beendet' : 'Gestartet'}</th><th>Von</th></tr></thead>
              <tbody>
                {jobs.data.jobs.map((j) => (
                  <JobRow key={j.id} job={j} history={history} selected={j.id === selected} onOpen={() => onSelect(j.id)} reload={reload} />
                ))}
              </tbody>
            </table>
          </div>
        )}
    </div>
  );
}

function JobRow({ job: j, history, selected, onOpen, reload }: {
  job: Job; history: boolean; selected: boolean; onOpen: () => void; reload: () => void;
}) {
  const st = stateLabel(j.state, j.run_after);
  const label = j.state === 'succeeded_hints' ? `Fertig, ${j.warnings} ${j.warnings === 1 ? 'Hinweis' : 'Hinweise'}` : st.label;
  const when = j.state === 'running' ? formatSince(j.started) : formatWhen(history ? j.finished : j.started ?? j.created);
  return (
    <tr className={selected ? 'selected' : ''} onClick={onOpen}>
      <td>
        <button type="button" className="row-link" onClick={(e) => (e.stopPropagation(), onOpen())}>{taskName(j.kind)}</button>
        {j.target && <div className="sub">{j.target}{j.total ? ` · ${formatNumber(j.total)} Dateien` : ''}</div>}
      </td>
      <td><StateChip label={label} tone={st.tone} /></td>
      <td className="stand">
        {j.stand}
        {j.state === 'running' && j.total ? (
          <>
            <div className="sub">{formatNumber(j.done ?? 0)} von {formatNumber(j.total)}</div>
            <div className="bar" role="progressbar" aria-valuenow={j.done ?? 0} aria-valuemax={j.total}>
              <div style={{ width: `${Math.round(((j.done ?? 0) / j.total) * 100)}%` }} />
            </div>
          </>
        ) : null}
        {j.merged > 0 && <div className="sub">{j.merged === 1 ? '1 weitere Anfrage' : `${j.merged} weitere Anfragen`} zusammengelegt</div>}
        {j.state === 'dead' && (
          <div className="sub">
            {j.source_id && (
              <><Link className="link-button" to={`/admin/quellen/${j.source_id}`} onClick={(e) => e.stopPropagation()}>Datenquelle öffnen</Link>{' · '}</>
            )}
            <button type="button" className="link-button" onClick={async (e) => {
              e.stopPropagation();
              await retryJob(j.id);
              reload();
            }}>Erneut versuchen</button>
          </div>
        )}
      </td>
      <td className="cell-mono nowrap">{when}</td>
      <td className="sub nowrap">{j.by}</td>
    </tr>
  );
}
