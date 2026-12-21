/**
 * Aufgaben → Zeitplan: when each task runs by itself. Times are Swiss time (the server reads cron lines in the
 * office's time zone, summer time included). An admin picks weekdays and a time, or "alle … Minuten"; a raw cron
 * line is only offered under "Erweitert" (board "Idee 4b").
 */
import { Modal, NumberInput, Switch, TextInput } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { formatAgo } from '../../format';
import { listSchedules, runSchedule, updateSchedule, type Schedule } from './api';
import { ErrorBox, Loading, Segments, useLoad } from './common';
import { describeSchedule, formatWhen, parseDaysAndTime, toCron, WEEKDAYS } from './tasks';

export function ScheduleTab() {
  const schedules = useLoad(listSchedules);
  const [editing, setEditing] = useState<Schedule | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  return (
    <>
      <ErrorBox message={schedules.error} />
      {message && <div role="status" className="tasks-message">{message}</div>}
      {!schedules.data && !schedules.error && <Loading />}
      {schedules.data && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead><tr><th>Aufgabe</th><th>Wann (Schweizer Zeit)</th><th>Nächster Lauf</th><th>Letzter Lauf</th><th>Eingeschaltet</th><th /></tr></thead>
            <tbody>
              {schedules.data.map((x) => (
                <tr key={x.id} className="static">
                  <td>
                    <div className="row-title">{x.label}</div>
                    {x.status && <div className="sub">{x.status}</div>}
                  </td>
                  <td>{describeSchedule(x)}</td>
                  <td className="cell-mono nowrap">{x.enabled ? formatWhen(x.next_run, new Date(), x.timezone) : '–'}</td>
                  <td className="cell-mono nowrap">{x.last_run ? formatAgo(x.last_run) : 'noch nie'}</td>
                  <td>
                    <Switch aria-label={`${x.label} eingeschaltet`} checked={x.enabled} onChange={async (e) => {
                      await updateSchedule(x.id, { enabled: e.currentTarget.checked });
                      schedules.reload();
                    }} />
                  </td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <button type="button" className="open-button" onClick={() => setEditing(x)}>Ändern</button>{' '}
                    <button type="button" className="open-button" onClick={async () => {
                      const r = await runSchedule(x.id);
                      setMessage(r.queued ? `«${x.label}» gestartet.` : `«${x.label}» wartet schon: die Anfrage wurde zusammengelegt.`);
                    }}>Jetzt ausführen</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Modal radius="lg" opened={editing !== null} onClose={() => setEditing(null)} title={editing?.label} centered>
        {editing && <TimingForm schedule={editing} onDone={() => (setEditing(null), schedules.reload())} />}
      </Modal>
    </>
  );
}

const MODES = [
  { value: 'days', label: 'Wochentage + Uhrzeit' },
  { value: 'interval', label: 'Alle … Minuten' },
];

export function TimingForm({ schedule, onDone }: { schedule: Schedule; onDone: () => void }) {
  const simple = parseDaysAndTime(schedule.cron);
  const [mode, setMode] = useState(schedule.interval_seconds ? 'interval' : 'days');
  const [minutes, setMinutes] = useState<number | string>(schedule.interval_seconds ? schedule.interval_seconds / 60 : 15);
  const [days, setDays] = useState<number[]>(simple?.days ?? [1]);
  const [time, setTime] = useState(simple?.time ?? '06:00');
  const [advanced, setAdvanced] = useState(!!schedule.cron && !simple);
  const [cron, setCron] = useState(schedule.cron ?? '');
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (mode === 'days' && !advanced && days.length === 0) {
      setError('Mindestens einen Wochentag wählen.');
      return;
    }
    try {
      await updateSchedule(schedule.id, mode === 'interval'
        ? { interval_seconds: Math.round(Number(minutes) * 60), cron: null }
        : { cron: advanced ? cron.trim() : toCron({ days, time }), interval_seconds: null });
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <Segments items={MODES} value={mode} onChange={setMode} label="Wann" />
      {mode === 'interval' && (
        <NumberInput label="Minuten" min={1} value={minutes} onChange={setMinutes} allowDecimal={false} />
      )}
      {mode === 'days' && !advanced && (
        <>
          <fieldset className="weekday-picker">
            <legend>Wochentage</legend>
            {WEEKDAYS.map((w) => (
              <label key={w.value}>
                <input type="checkbox" checked={days.includes(w.value)} onChange={(e) =>
                  setDays(e.currentTarget.checked ? [...days, w.value] : days.filter((d) => d !== w.value))} />
                <span title={w.long}>{w.short}</span>
              </label>
            ))}
          </fieldset>
          <TextInput type="time" label="Uhrzeit (Schweizer Zeit)" value={time} onChange={(e) => setTime(e.currentTarget.value)} required />
        </>
      )}
      {mode === 'days' && advanced && (
        <TextInput label="Cron-Zeile (Schweizer Zeit)" value={cron} onChange={(e) => setCron(e.currentTarget.value)} className="mono"
          description="Minute Stunde Tag Monat Wochentag, z. B. «0 6 * * 1» = montags 06:00." />
      )}
      {mode === 'days' && (
        <button type="button" className="link-button" style={{ alignSelf: 'flex-start' }} onClick={() => {
          if (!advanced) setCron(toCron({ days, time }));
          setAdvanced(!advanced);
        }}>{advanced ? 'Einfach: Wochentage + Uhrzeit' : 'Erweitert: Cron-Zeile'}</button>
      )}
      {error && <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>{error}</div>}
      <div className="admin-actions"><button type="submit" className="primary-button">Speichern</button></div>
    </form>
  );
}
