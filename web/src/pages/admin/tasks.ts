/**
 * Words and small helpers for the Aufgaben page (/admin/aufgaben): task names, states, what comes next, and the
 * schedule times as weekdays plus a time of day. Plain functions, tested in tasks.test.ts.
 */

/** German names for job kinds (board "Idee 4b": verb + thing). Unknown kinds are shown as they are. */
export const TASK_NAME: Record<string, string> = {
  'sources.sync': 'Quelle abgleichen',
  'sources.sync_all': 'Quelle abgleichen',
  'index.process_pending': 'Neue Dateien indexieren',
  'index.refresh_meta': 'Rechte und Projekte aktualisieren',
  'index.rebuild': 'Suchindex neu aufbauen',
  'index.hash_missing': 'Prüfsummen für Doppelte nachrechnen',
  'index.read_facts': 'Angaben zu älteren Dateien lesen',
  'norms.reindex': 'Normenregister indexieren',
  'norms.check_watches': 'Normen- und Gesetzesseiten prüfen',
  'norms.check_replacements': 'Ersetzte Normen melden',
  'grundlagen.check_deadlines': 'Fristen in Verträgen melden',
  'grundlagen.load_text': 'Volltext in den Index laden',
  'housekeeping.prune': 'Alte Einträge aufräumen',
  'daten.fetch': 'Daten aus Bund und Kantonen abrufen',
  'daten.fetch_all': 'Daten aus Bund und Kantonen abrufen',
  'daten.fetch_sites': 'Daten zu Projektstandorten abrufen',
  'parcel.checks': 'Daten zu einem Grundstück abrufen',
};

export const taskName = (kind: string) => TASK_NAME[kind] ?? kind;

/** The steps a job of this kind goes through, so the side panel can show the ones still to come. */
export const TASK_STEPS: Record<string, string[]> = {
  'sources.sync': ['Verbindung zur Quelle', 'Dateien auflisten', 'Dateien vergleichen', 'Neue Dateien zum Indexieren einplanen'],
  'index.process_pending': ['Dateien lesen und indexieren'],
  'index.hash_missing': ['Prüfsummen berechnen'],
  'index.read_facts': ['Angaben zu den Dateien lesen'],
  'index.rebuild': ['Suchindex leeren', 'Dateien neu eintragen', 'Normenregister eintragen'],
};

/** What runs after a job of this kind ("Danach" in the side panel). */
export const TASK_NEXT: Record<string, string> = {
  'sources.sync': 'Neue Dateien indexieren',
  'sources.sync_all': 'Quelle abgleichen, für jede Quelle',
  'norms.check_replacements': 'Meldungen an die Projekte',
  'grundlagen.check_deadlines': 'Meldungen unter Grundlagen',
  'grundlagen.load_text': 'Normenregister neu indexieren',
};

export type Tone = 'blue' | 'grey' | 'amber' | 'red' | 'green';

/** The state of a job as the server reports it (api/admin_jobs.py), with its label and colour. */
export function stateLabel(state: string, runAfter?: string, now: Date = new Date()): { label: string; tone: Tone } {
  switch (state) {
    case 'running': return { label: 'Läuft', tone: 'blue' };
    case 'waiting': return { label: 'Wartet', tone: 'grey' };
    case 'waiting_same': return { label: 'Wartet auf gleichen Auftrag', tone: 'grey' };
    case 'waiting_rebuild': return { label: 'Wartet auf Neuaufbau', tone: 'grey' };
    case 'retry': {
      const min = runAfter ? Math.max(1, Math.ceil((new Date(runAfter).getTime() - now.getTime()) / 60000)) : null;
      return { label: min ? `Neuer Versuch in ${min} Min.` : 'Neuer Versuch', tone: 'amber' };
    }
    case 'succeeded': return { label: 'Fertig', tone: 'green' };
    case 'succeeded_hints': return { label: 'Fertig mit Hinweisen', tone: 'amber' };
    case 'dead': return { label: 'Fehlgeschlagen', tone: 'red' };
    case 'cancelled': return { label: 'Abgebrochen', tone: 'grey' };
    case 'merged': return { label: 'Zusammengelegt', tone: 'grey' };
    default: return { label: state, tone: 'grey' };
  }
}

const pad = (n: number) => String(n).padStart(2, '0');

/** "seit 4 Min." for a running job. */
export function formatSince(iso: string | null, now: Date = new Date()): string {
  if (!iso) return '';
  const min = Math.floor((now.getTime() - new Date(iso).getTime()) / 60000);
  if (min < 1) return 'seit gerade eben';
  if (min < 60) return `seit ${min} Min.`;
  return `seit ${Math.floor(min / 60)} Std. ${min % 60} Min.`;
}

/** Year, month, day, hour and minute of a moment, in `timeZone` (the browser's when not given). */
function parts(d: Date, timeZone?: string) {
  const f = new Intl.DateTimeFormat('de-CH', {
    timeZone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });
  const p = Object.fromEntries(f.formatToParts(d).map((x) => [x.type, x.value]));
  return { y: Number(p.year), m: p.month, d: p.day, time: `${p.hour}:${p.minute}` };
}

/** "heute 06:00", "gestern 22:14", or "18.12. 06:00"; in `timeZone` when given (schedules: Swiss time). */
export function formatWhen(iso: string | null, now: Date = new Date(), timeZone?: string): string {
  if (!iso) return '';
  const a = parts(new Date(iso), timeZone);
  const b = parts(now, timeZone);
  const day = (x: typeof a) => Date.UTC(x.y, Number(x.m) - 1, Number(x.d));
  const diff = Math.round((day(b) - day(a)) / 86400000);
  if (diff === 0) return `heute ${a.time}`;
  if (diff === 1) return `gestern ${a.time}`;
  if (diff === -1) return `morgen ${a.time}`;
  return `${a.d}.${a.m}. ${a.time}`;
}

/** 252 s -> "4 Min.", 42 s -> "42 s". */
export function formatSeconds(s: number): string {
  if (s < 60) return `${Math.max(0, Math.round(s))} s`;
  if (s < 3600) return `${Math.round(s / 60)} Min.`;
  return `${Math.floor(s / 3600)} Std. ${Math.round((s % 3600) / 60)} Min.`;
}

// ── Schedules: weekdays + time (board "Idee 4b") ────────────────────────────

/** Monday first, as on a Swiss calendar. Values are cron day numbers (0 = Sunday). */
export const WEEKDAYS = [
  { value: 1, short: 'Mo', long: 'Montag' },
  { value: 2, short: 'Di', long: 'Dienstag' },
  { value: 3, short: 'Mi', long: 'Mittwoch' },
  { value: 4, short: 'Do', long: 'Donnerstag' },
  { value: 5, short: 'Fr', long: 'Freitag' },
  { value: 6, short: 'Sa', long: 'Samstag' },
  { value: 0, short: 'So', long: 'Sonntag' },
];

export interface DaysAndTime {
  days: number[];
  time: string; // "06:00"
}

/**
 * "0 6 * * 1" -> { days: [1], time: "06:00" }. Only the plain "minute hour * * days" form; anything else (steps,
 * several hours, days of the month) returns null and stays a cron line under "Erweitert".
 */
export function parseDaysAndTime(cron: string | null): DaysAndTime | null {
  if (!cron) return null;
  const m = /^(\d{1,2}) (\d{1,2}) \* \* (\*|[0-7](?:[-,][0-7])*)$/.exec(cron.trim());
  if (!m) return null;
  const minute = Number(m[1]);
  const hour = Number(m[2]);
  if (minute > 59 || hour > 23) return null;
  const days = new Set<number>();
  if (m[3] === '*') [0, 1, 2, 3, 4, 5, 6].forEach((d) => days.add(d));
  else {
    for (const part of m[3].split(',')) {
      const [a, b] = part.split('-').map(Number);
      for (let d = a; d <= (b ?? a); d += 1) days.add(d % 7);
    }
  }
  return { days: WEEKDAYS.map((w) => w.value).filter((d) => days.has(d)), time: `${pad(hour)}:${pad(minute)}` };
}

/** { days: [1, 3], time: "06:30" } -> "30 6 * * 1,3"; every day -> "30 6 * * *". */
export function toCron({ days, time }: DaysAndTime): string {
  const [h, m] = time.split(':').map(Number);
  const sorted = [...new Set(days)].sort((a, b) => a - b);
  return `${m} ${h} * * ${sorted.length === 7 ? '*' : sorted.join(',')}`;
}

/** "Täglich, 05:30", "Montag, 06:00", "Mo, Mi, Fr, 06:00", "Mo–Fr, 07:00". */
export function describeDaysAndTime({ days, time }: DaysAndTime): string {
  const order = WEEKDAYS.filter((w) => days.includes(w.value));
  let when: string;
  if (order.length === 7) when = 'Täglich';
  else if (order.length === 1) when = order[0].long;
  else if (order.map((w) => w.value).join() === '1,2,3,4,5') when = 'Mo–Fr';
  else when = order.map((w) => w.short).join(', ');
  return `${when}, ${time}`;
}

/** How a schedule runs, in words: "Alle 15 Min.", "Montag, 06:00", or the cron line when it is not that simple. */
export function describeSchedule(s: { interval_seconds: number | null; cron: string | null }): string {
  if (s.cron) {
    const dt = parseDaysAndTime(s.cron);
    return dt ? describeDaysAndTime(dt) : `cron ${s.cron}`;
  }
  const min = Math.round((s.interval_seconds ?? 0) / 60);
  if (min % 1440 === 0) return min === 1440 ? 'Täglich' : `Alle ${min / 1440} Tage`;
  if (min % 60 === 0) return min === 60 ? 'Stündlich' : `Alle ${min / 60} Std.`;
  return `Alle ${min} Min.`;
}
