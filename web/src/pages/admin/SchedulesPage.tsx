/**
 * /admin/zeitplaene: the built-in schedules (read the NAS every 15 min., check norm pages on Mondays …). Each runs
 * either every N minutes or on a cron line (5 fields, UTC), as in Vigildex.
 */
import { Modal, NumberInput, SegmentedControl, Switch, TextInput } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { formatAgo, formatDate } from '../../format';
import { listSchedules, runSchedule, updateSchedule, type Schedule } from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';
import { formatInterval } from './settingsForm';

export function SchedulesPage() {
  const schedules = useLoad(listSchedules);
  const [editing, setEditing] = useState<Schedule | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  return (
    <>
      <AdminTabs />
      <ErrorBox message={schedules.error} />
      {message && <div role="status" style={{ fontSize: 13 }}>{message}</div>}
      {!schedules.data && !schedules.error && <Loading />}
      {schedules.data && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead><tr><th>Zeitplan</th><th>Wann</th><th>Nächster Lauf</th><th>Letzter Lauf</th><th>Aktiv</th><th /></tr></thead>
            <tbody>
              {schedules.data.map((x) => (
                <tr key={x.id} className="static">
                  <td>
                    <div className="doc-name">{x.label}</div>
                    {x.status && <div className="path">{x.status}</div>}
                  </td>
                  <td className="cell-mono">{x.cron ? `cron ${x.cron} (UTC)` : `alle ${formatInterval(x.interval_seconds)}`}</td>
                  <td className="cell-mono">{x.enabled ? `${formatDate(x.next_run)} ${new Date(x.next_run).toLocaleTimeString('de-CH', { hour: '2-digit', minute: '2-digit' })}` : '–'}</td>
                  <td className="cell-mono">{x.last_run ? formatAgo(x.last_run) : 'noch nie'}</td>
                  <td>
                    <Switch aria-label={`${x.label} aktiv`} checked={x.enabled} onChange={async (e) => {
                      await updateSchedule(x.id, { enabled: e.currentTarget.checked });
                      schedules.reload();
                    }} />
                  </td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <button type="button" className="open-button" onClick={() => setEditing(x)}>Ändern</button>{' '}
                    <button type="button" className="open-button" onClick={async () => {
                      const r = await runSchedule(x.id);
                      setMessage(r.queued ? `«${x.label}» gestartet.` : `«${x.label}» läuft schon.`);
                    }}>Jetzt ausführen</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Modal className="admin-modal" opened={editing !== null} onClose={() => setEditing(null)} title={editing?.label} centered>
        {editing && <TimingForm schedule={editing} onDone={() => (setEditing(null), schedules.reload())} />}
      </Modal>
    </>
  );
}

function TimingForm({ schedule, onDone }: { schedule: Schedule; onDone: () => void }) {
  const [mode, setMode] = useState(schedule.cron ? 'cron' : 'interval');
  const [minutes, setMinutes] = useState<number | string>(schedule.interval_seconds ? schedule.interval_seconds / 60 : 15);
  const [cron, setCron] = useState(schedule.cron ?? '0 6 * * 1');
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await updateSchedule(schedule.id, mode === 'cron'
        ? { cron: cron.trim(), interval_seconds: null }
        : { interval_seconds: Math.round(Number(minutes) * 60), cron: null });
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <SegmentedControl value={mode} onChange={setMode} radius={8}
        data={[{ value: 'interval', label: 'Alle … Minuten' }, { value: 'cron', label: 'Zu festen Zeiten (cron)' }]} />
      {mode === 'interval' ? (
        <NumberInput label="Minuten" min={1} value={minutes} onChange={setMinutes} allowDecimal={false} />
      ) : (
        <TextInput label="Cron (UTC)" value={cron} onChange={(e) => setCron(e.currentTarget.value)} className="mono"
          description="Minute Stunde Tag Monat Wochentag, z. B. «0 6 * * 1» = montags 06:00 UTC (07:00 Zürich im Winter)." />
      )}
      {error && <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>{error}</div>}
      <div className="admin-actions"><button type="submit" className="primary-button">Speichern</button></div>
    </form>
  );
}
