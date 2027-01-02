import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { DuplicateList, Job, JobDetail, NasOverview, Provider, Schedule, Source, TreeLevel } from './api';
import { formatPercent, formatSize, typeQuery } from './AdminHome';
import { formatShare } from './DuplicatesPage';
import AdminRoutes from './routes';
import { SMB_SCHEMA } from './fixtures';

const SMB: Provider = {
  id: 'smb.share', name: 'NAS-Freigabe (SMB)', description: 'Liest eine SMB-Freigabe.', version: '1.0.0',
  capabilities: ['files.source/1'], source_permissions: false, settings_schema: SMB_SCHEMA,
  secrets: [{ key: 'password', label: 'Passwort des NAS-Kontos', required: true, help: null }],
};

const SOURCE: Source = {
  id: 's1', name: 'NAS Projekte', provider_id: 'smb.share', provider: 'NAS-Freigabe (SMB)',
  settings: { server: 'nas', share: 'Projekte', base_path: '', username: 'dossra', port: 445, encrypt: false, open_url: null, exclude: [] },
  secrets: [{ key: 'password', label: 'Passwort des NAS-Kontos', set: true }], default_groups: ['projekte'],
  ocr_enabled: true, ocr_images: false, enabled: true, last_sync: null, status: null, files: 12, indexed: 10, errors: 0,
  address: 'smb://nas/Projekte', state_state: 'ok', state_text: 'OK', state_hint: null, rules: 1,
};
const SOURCE_DETAIL = { ...SOURCE, runs: [{ id: 'j9', status: 'succeeded', ok: true, text: '3 neu, 1 geändert', at: '2026-12-21T02:14:00Z' }], next_run: null };

type Call = { method: string; url: string; body: unknown };
let calls: Call[] = [];

/** A fake server: answers by method + path; records every call. */
function mockServer(routes: Record<string, unknown>) {
  calls = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const path = url.split('?')[0];
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const key = `${method} ${path}`;
    if (!(key in routes)) return new Response(JSON.stringify({ detail: 'nicht gemockt: ' + key }), { status: 404 });
    return new Response(JSON.stringify(routes[key]), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
}

function show(path: string) {
  return render(
    <MantineProvider env="test">
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin/*" element={<AdminRoutes />} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('new source', () => {
  it('fills the form from a pasted address and tests it before saving', async () => {
    mockServer({
      'GET /api/admin/providers': [SMB],
      'GET /api/admin/groups': ['projekte'],
      'POST /api/admin/sources/check': { ok: true, detail: 'Freigabe lesbar' },
    });
    const user = userEvent.setup();
    show('/admin/quellen/neu');
    await user.click(await screen.findByRole('button', { name: /NAS-Freigabe \(SMB\)/ }));
    await user.type(screen.getByLabelText('Adresse'), 'smb://dossra@nas.buero.local/Projekte/2024');
    expect(screen.getByText('nas.buero.local')).toBeInTheDocument(); // the parts, read from the address
    expect(screen.getByLabelText(/^Benutzername/)).toHaveValue('dossra');
    expect(screen.getByLabelText(/^Name in Dossra/)).toHaveValue('Projekte');
    await user.click(screen.getByRole('button', { name: 'Einzeln bearbeiten' }));
    expect(screen.getByLabelText(/^Server/)).toHaveValue('nas.buero.local');
    expect(screen.getByLabelText(/^Freigabe/)).toHaveValue('Projekte');
    expect(screen.getByLabelText(/^Unterordner/)).toHaveValue('2024');
    await user.type(screen.getByLabelText(/^Passwort des NAS-Kontos/), 'geheim');
    await user.click(screen.getByRole('button', { name: 'Verbindung testen' }));
    expect(await screen.findByText(/Verbindung ok: Freigabe lesbar/)).toBeInTheDocument();
    const check = calls.find((c) => c.url === '/api/admin/sources/check')!;
    expect(check.body).toMatchObject({
      provider_id: 'smb.share', secrets: { password: 'geheim' },
      settings: { server: 'nas.buero.local', share: 'Projekte', base_path: '2024', username: 'dossra', open_url: 'smb://nas.buero.local/Projekte/2024' },
    });
  });
});

describe('source list', () => {
  it('shows the state in plain words and duplicates a source with another share', async () => {
    mockServer({
      'GET /api/admin/sources': [SOURCE, { ...SOURCE, id: 's2', name: 'NAS Archiv', state_state: 'error', state_text: 'Passwort fehlt' }],
      'GET /api/admin/providers': [SMB],
      'POST /api/admin/sources/s1/duplicate': { ...SOURCE, id: 's3', name: 'NAS Administration', queued: true },
      'GET /api/admin/sources/s3': { ...SOURCE_DETAIL, id: 's3', name: 'NAS Administration' },
      'GET /api/admin/groups': [],
      'GET /api/admin/rules': [],
    });
    const user = userEvent.setup();
    show('/admin/quellen');
    expect(await screen.findByText('Passwort fehlt')).toBeInTheDocument();
    expect(screen.getAllByText('smb://nas/Projekte')).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: 'Weitere Aktionen für NAS Projekte' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Duplizieren' }));
    const share = await screen.findByLabelText(/^Freigabe/);
    await user.clear(share);
    await user.type(share, 'Administration');
    expect(screen.getByLabelText(/^Name/)).toHaveValue('NAS Administration'); // the name follows the share
    expect(screen.getByText('übernommen')).toBeInTheDocument(); // the password comes along, never its value
    await user.click(screen.getByRole('checkbox', { name: /Ordnerregeln übernehmen \(1 Regel\)/ }));
    await user.click(screen.getByRole('button', { name: 'Kopie anlegen und lesen' }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/duplicate'))).toBe(true));
    expect(calls.find((c) => c.url.endsWith('/duplicate'))!.body).toMatchObject({
      name: 'NAS Administration', copy_rules: true, settings: { server: 'nas', share: 'Administration', username: 'dossra', open_url: null },
    });
    expect(await screen.findByRole('heading', { name: 'NAS Administration' })).toBeInTheDocument();
  });
});

describe('source detail', () => {
  it('says what failed and what to do', async () => {
    mockServer({
      'GET /api/admin/sources/s1': { ...SOURCE_DETAIL, state_state: 'error', state_text: 'Passwort fehlt', state_hint: 'Trag das Passwort ein.' },
      'GET /api/admin/providers': [SMB],
      'GET /api/admin/groups': [],
      'GET /api/admin/rules': [],
    });
    show('/admin/quellen/s1/einstellungen');
    expect(await screen.findByText('Letzter Lauf fehlgeschlagen')).toBeInTheDocument();
    expect(screen.getByText('Trag das Passwort ein.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '3 neu, 1 geändert' })).toHaveAttribute('href', '/admin/aufgaben/j9');
  });

  it('never shows the stored password and keeps it when left empty', async () => {
    mockServer({
      'GET /api/admin/sources/s1': SOURCE_DETAIL,
      'GET /api/admin/providers': [SMB],
      'GET /api/admin/groups': ['projekte'],
      'GET /api/admin/rules': [{ id: 'r1', source_id: 's1', path: '_Office/Personal', groups: [], note: 'nur GL' }],
      'GET /api/admin/sources/s1/folders': [{ path: 'Projekte', name: 'Projekte', files: 10 }],
      'PATCH /api/admin/sources/s1': SOURCE,
    });
    const user = userEvent.setup();
    show('/admin/quellen/s1/einstellungen');
    expect(await screen.findByText('_Office/Personal')).toBeInTheDocument();
    expect(screen.getByText('niemand')).toBeInTheDocument();
    const pw = screen.getByLabelText(/^Passwort des NAS-Kontos/);
    expect(pw).toHaveValue('');
    expect(screen.getByText(/Gespeichert \(verschlüsselt\)/)).toBeInTheDocument();
    expect(screen.getByText('Alles gespeichert.')).toBeInTheDocument();
    await user.click(screen.getByRole('switch', { name: 'Gescannte PDFs mit OCR lesen' }));
    expect(screen.getByText(/1 Änderung nicht gespeichert: OCR/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    const saved = calls.find((c) => c.method === 'PATCH')!.body as Record<string, unknown>;
    expect(saved.secrets).toEqual({});
    expect(saved.ocr_enabled).toBe(false);
    expect(saved).not.toHaveProperty('provider_id');
  });

  it('shows what is in the index, folder by folder, with problems first on request', async () => {
    const folder = { name: '2205', path: '2205', files: 3, problems: 1, modified: '2026-12-20T10:00:00Z' };
    const content = {
      source: { id: 's1', name: 'NAS Projekte' }, path: '',
      totals: { files: 4, indexed: 2, waiting: 0, names: 1, problems: 1, folders: 1, hidden: 7 },
      types: [{ ext: 'pdf', files: 3 }], levels: [{ path: '', folders: [folder] }],
      files: [{ id: 'd1', name: 'Liesmich.txt', ext: 'txt', size: 120, modified: '2026-12-01T10:00:00Z', state: 'indexed', label: 'Im Index', detail: '1 Seite · Text gelesen', folder: '' }],
      in_folder: 1, deep: false, offset: 0, more: false,
    };
    mockServer({
      'GET /api/admin/sources/s1': SOURCE_DETAIL,
      'GET /api/admin/providers': [SMB],
      'GET /api/admin/sources/s1/content': content,
    });
    const user = userEvent.setup();
    show('/admin/quellen/s1');
    expect(await screen.findByText('Liesmich.txt')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Inhalt' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByText('1 mit Fehlern')).toBeInTheDocument();
    expect(screen.getByText(/7 Dateien liegen in Ordnern, die du auf dem NAS nicht siehst/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Liesmich\.txt/ })).toHaveAttribute('href', '/dateien/d1');
    await user.click(screen.getByRole('button', { name: /Probleme/ }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('zustand=probleme'))).toBe(true));
  });
});

const JOB: Job = {
  id: 'j1', kind: 'sources.sync', status: 'running', state: 'running', stand: 'Dateien vergleichen', target: 'NAS Projekte', source_id: 's1',
  by: 'Zeitplan', attempts: 1, max_attempts: 5, merged: 0, warnings: 0, done: 480, total: 1200,
  steps: [{ name: 'Verbindung zur Quelle', state: 'done' }, { name: 'Dateien auflisten', state: 'done' }, { name: 'Dateien vergleichen', state: 'running' }],
  created: '2026-12-21T13:50:00Z', run_after: '2026-12-21T13:50:00Z', started: '2026-12-21T13:52:00Z', finished: null, error: null, result: null,
};
const FOLLOW_UP: Job = { ...JOB, id: 'j2', status: 'queued', state: 'waiting_same', stand: 'Startet, sobald der laufende Auftrag fertig ist.', merged: 2, steps: [], done: null, total: null, started: null, by: 'L. Muster' };
const DETAIL: JobDetail = {
  ...JOB,
  log: [
    { ts: '2026-12-21T13:52:01Z', attempt: 1, level: 'info', event: 'started', message: 'Versuch 1 von 5 gestartet' },
    { ts: '2026-12-21T13:53:40Z', attempt: 1, level: 'warning', event: null, message: 'Kein Zugriff: Projekte/HR' },
    { ts: '2026-12-21T13:53:41Z', attempt: 1, level: 'info', event: 'ok', message: 'Indexiert: Projekte/2401/plan.pdf · 12 Seiten' },
    { ts: '2026-12-21T13:53:42Z', attempt: 1, level: 'error', event: null, message: 'Fehler: Projekte/2401/kaputt.pdf · Lesen fehlgeschlagen' },
  ],
};
const SCHEDULE: Schedule = {
  id: 'sc1', operation: 'norms.check_watches', label: 'Normen- und Gesetzesseiten prüfen', interval_seconds: null,
  cron: '0 6 * * 1', timezone: 'Europe/Zurich', enabled: true, next_run: '2026-12-28T05:00:00Z', last_run: null, status: null,
};

describe('Aufgaben', () => {
  it('shows states, merged requests, and a job with steps and a filterable log', async () => {
    mockServer({
      'GET /api/admin/jobs': { jobs: [JOB, FOLLOW_UP], counts: { running: 1, waiting: 1, retry: 0, dead: 0 } },
      'GET /api/admin/jobs/j1': DETAIL,
      'GET /api/admin/schedules': [SCHEDULE],
    });
    const user = userEvent.setup();
    show('/admin/aufgaben');
    expect(await screen.findByText('Wartet auf gleichen Auftrag')).toBeInTheDocument();
    expect(screen.getByText('2 weitere Anfragen zusammengelegt')).toBeInTheDocument();
    expect(screen.getByText('480 von 1\'200')).toBeInTheDocument();
    await user.click(screen.getAllByRole('button', { name: 'Quelle abgleichen' })[0]);
    const panel = await screen.findByRole('complementary', { name: 'Auftrag' });
    expect(within(panel).getByText(/Dateien vergleichen, 40 %/)).toBeInTheDocument();
    expect(within(panel).getByText('Neue Dateien zum Indexieren einplanen')).toBeInTheDocument();
    expect(within(panel).getByText('Versuch 1 von 5 gestartet')).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Hinweise' }));
    expect(within(panel).queryByText('Versuch 1 von 5 gestartet')).not.toBeInTheDocument();
    expect(within(panel).getByText('Kein Zugriff: Projekte/HR')).toBeInTheDocument();
    expect(within(panel).queryByText(/Indexiert: Projekte/)).not.toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Fehler' }));
    expect(within(panel).getByText(/kaputt\.pdf/)).toBeInTheDocument();
    expect(within(panel).queryByText('Kein Zugriff: Projekte/HR')).not.toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Alles' }));
    // One line per file: the file and its result, marked OK when it was indexed.
    const line = within(panel).getByText('Indexiert: Projekte/2401/plan.pdf · 12 Seiten').closest('.job-log-line')!;
    expect(within(line as HTMLElement).getByText('OK')).toBeInTheDocument();
  });

  it('opens the job from the side panel as a full page', async () => {
    mockServer({
      'GET /api/admin/jobs': { jobs: [JOB], counts: { running: 1, waiting: 0, retry: 0, dead: 0 } },
      'GET /api/admin/jobs/j1': DETAIL,
      'GET /api/admin/schedules': [SCHEDULE],
    });
    const user = userEvent.setup();
    show('/admin/aufgaben?auftrag=j1');
    const panel = await screen.findByRole('complementary', { name: 'Auftrag' });
    await user.click(await within(panel).findByRole('link', { name: /Ganze Seite/ }));
    expect(await screen.findByRole('heading', { name: 'Quelle abgleichen' })).toBeInTheDocument();
    expect(screen.queryByRole('complementary', { name: 'Auftrag' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: '← Aufgaben' })).toHaveAttribute('href', '/admin/aufgaben?auftrag=j1');
    expect(screen.getByRole('link', { name: 'Datenquelle öffnen' })).toHaveAttribute('href', '/admin/quellen/s1');
  });

  it('shows one job on its own page: facts, counts per filter, attempt column and log search', async () => {
    mockServer({ 'GET /api/admin/jobs/j1': { ...DETAIL, merged: 2, warnings: 1 } });
    const user = userEvent.setup();
    show('/admin/aufgaben/j1');
    expect(await screen.findByRole('heading', { name: 'Quelle abgleichen' })).toBeInTheDocument();
    expect(screen.getByText(/Dateien vergleichen · 480 von 1'200/)).toBeInTheDocument();
    expect(screen.getByText('2 weitere Anfragen')).toBeInTheDocument();
    expect(screen.getByText('1 Hinweis · 1 Fehler')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Alles 4' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hinweise 2' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Fehler 1' })).toBeInTheDocument();
    expect(screen.getByText('4 Zeilen')).toBeInTheDocument();
    expect(screen.getAllByTitle('Versuch 1')).toHaveLength(4);
    await user.type(screen.getByRole('searchbox', { name: 'Im Protokoll suchen' }), 'plan.pdf');
    expect(screen.getByText('Indexiert: Projekte/2401/plan.pdf · 12 Seiten')).toBeInTheDocument();
    expect(screen.queryByText('Kein Zugriff: Projekte/HR')).not.toBeInTheDocument();
    await user.clear(screen.getByRole('searchbox', { name: 'Im Protokoll suchen' }));
    await user.type(screen.getByRole('searchbox', { name: 'Im Protokoll suchen' }), 'gibtsnicht');
    expect(screen.getByText('Keine Zeile passt zur Suche.')).toBeInTheDocument();
  });

  it('shows why a failed job failed and offers a retry on its page', async () => {
    mockServer({
      'GET /api/admin/jobs/j1': { ...DETAIL, status: 'dead', state: 'dead', finished: '2026-12-21T13:55:00Z', error: 'Anmeldung am NAS abgelehnt.' },
      'POST /api/admin/jobs/j1/retry': { ok: true },
    });
    const user = userEvent.setup();
    show('/admin/aufgaben/j1');
    expect(await screen.findByRole('alert')).toHaveTextContent('Anmeldung am NAS abgelehnt.');
    expect(screen.getByText('Beendet')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Abbrechen' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Erneut versuchen' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url.endsWith('/retry'))).toBe(true));
  });

  it('says so when the job does not exist', async () => {
    mockServer({});
    show('/admin/aufgaben/fehlt');
    expect(await screen.findByText(/nicht gemockt/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '← Aufgaben' })).toBeInTheDocument();
  });

  it('edits a schedule as weekdays and a time in Swiss time', async () => {
    mockServer({
      'GET /api/admin/schedules': [SCHEDULE],
      'PATCH /api/admin/schedules/sc1': SCHEDULE,
    });
    const user = userEvent.setup();
    show('/admin/zeitplaene');
    expect(await screen.findByText('Montag, 06:00')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Ändern' }));
    await user.click(await screen.findByRole('checkbox', { name: 'Mi' }));
    await user.click(screen.getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ cron: '0 6 * * 1,3', interval_seconds: null });
  });
});

describe('Doppelte Dateien', () => {
  const MB = 1024 * 1024;
  const LIST: DuplicateList = {
    totals: { groups: 2, extra_files: 4, wasted: 3 * 18 * MB + 2 * MB, archive: 500 * MB, share: (56 * MB) / (500 * MB) },
    missing_hash: 0, hashing: false,
    groups: [
      {
        sha256: 'a'.repeat(64), name: 'Baueingabe_Plaene.pdf', ext: 'pdf', size: 18 * MB, count: 4, wasted: 54 * MB,
        files: [
          { id: 'd1', source: 'NAS', path: 'Projekte/2401_Muster/Baueingabe/Baueingabe_Plaene.pdf', name: 'Baueingabe_Plaene.pdf', modified: '2023-03-04T10:00:00Z', open_url: null, original: true },
          { id: 'd2', source: 'NAS', path: 'Archiv/2023/Baueingabe_Plaene Kopie.pdf', name: 'Baueingabe_Plaene Kopie.pdf', modified: '2023-05-01T10:00:00Z', open_url: null, original: false },
          { id: 'd3', source: 'NAS', path: 'Austausch/Baueingabe.pdf', name: 'Baueingabe.pdf', modified: '2023-06-01T10:00:00Z', open_url: null, original: false },
          { id: 'd4', source: 'NAS', path: 'Mitarbeitende/lm/Baueingabe.pdf', name: 'Baueingabe.pdf', modified: '2024-01-01T10:00:00Z', open_url: null, original: false },
        ],
      },
      {
        sha256: 'b'.repeat(64), name: 'Logo.png', ext: 'png', size: 2 * MB, count: 2, wasted: 2 * MB,
        files: [
          { id: 'd5', source: 'NAS', path: 'Vorlagen/Logo.png', name: 'Logo.png', modified: '2020-01-01T10:00:00Z', open_url: null, original: true },
          { id: 'd6', source: 'NAS', path: 'Projekte/2402/Logo.png', name: 'Logo.png', modified: '2021-01-01T10:00:00Z', open_url: null, original: false },
        ],
      },
    ],
    options: { sources: [{ id: 's1', name: 'NAS' }], types: ['pdf', 'png'], projects: [{ id: 'p1', number: '2401', name: 'Wohnhaus Muster' }] },
  };

  it('shows totals, the original and the copies, and never offers to delete', async () => {
    mockServer({ 'GET /api/admin/duplicates': LIST });
    show('/admin/doppelte');
    expect(await screen.findByText('Gruppen mit Kopien')).toBeInTheDocument();
    expect(screen.getByText('54 MB')).toBeInTheDocument(); // wasted space of the first group
    expect(screen.getByText('11 %')).toBeInTheDocument();
    // The first group is open: the oldest file is the original.
    const original = screen.getByText('Projekte/2401_Muster/Baueingabe/Baueingabe_Plaene.pdf').closest('li')!;
    expect(within(original).getByText('Original (ältestes)')).toBeInTheDocument();
    expect(screen.getAllByText('Original (ältestes)')).toHaveLength(1);
    expect(screen.queryByText('Vorlagen/Logo.png')).not.toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: /Logo\.png/ }));
    expect(screen.getByText('Vorlagen/Logo.png')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /löschen/i })).not.toBeInTheDocument();
    expect(screen.getByText(/Dossra löscht nichts/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Liste als Excel' })).toHaveAttribute('href', '/api/admin/duplicates.csv');
  });

  it('filters by size and type through the URL and the server', async () => {
    mockServer({ 'GET /api/admin/duplicates': LIST });
    const user = userEvent.setup();
    show('/admin/doppelte?typ=pdf');
    await screen.findByText('Gruppen mit Kopien');
    await user.click(screen.getByRole('button', { name: 'Grösse' }));
    await user.click(await screen.findByText('Grösser als 10 MB'));
    await waitFor(() => expect(calls.at(-1)!.url).toContain('min_mb=10'));
    expect(calls.at(-1)!.url).toContain('typ=pdf');
    expect(screen.getByRole('link', { name: 'Liste als Excel' }).getAttribute('href')).toContain('min_mb=10');
  });

  it('offers to compute missing hashes', async () => {
    mockServer({
      'GET /api/admin/duplicates': { ...LIST, missing_hash: 1200 },
      'POST /api/admin/duplicates/hash': { queued: true, job_id: 'j1' },
    });
    show('/admin/doppelte');
    expect(await screen.findByText(/1'200 Dateien haben noch keine Prüfsumme/)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Jetzt nachrechnen' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/api/admin/duplicates/hash')).toBe(true));
  });

  it('formats the share of the archive', () => {
    expect(formatShare(0.112)).toBe('11 %');
    expect(formatShare(0.004)).toBe('0,4 %');
    expect(formatShare(0.0004)).toBe('< 0,1 %');
    expect(formatShare(0)).toBe('0 %');
  });
});

describe('Übersicht (Was liegt auf meinem NAS?)', () => {
  const GB = 1024 ** 3;
  const OVERVIEW: NasOverview = {
    totals: { bytes: 3.44 * 1024 * GB, files: 149447, folders: 12904, sources: 2, indexed: 143469, pending: 212,
      share_indexed: 0.96, recent_bytes: 38 * GB, recent_files: 900, recent_kind: 'Fotos', recent_days: 30 },
    kinds: [
      { key: 'videos', label: 'Videos', ext: ['mp4', 'mov'], files: 2904, bytes: 1180 * GB },
      { key: 'fotos', label: 'Fotos', ext: ['jpg', 'heic'], files: 84210, bytes: 1620 * GB },
      { key: 'musik', label: 'Musik', ext: ['mp3'], files: 0, bytes: 0 },
      { key: 'andere', label: 'Andere', ext: [], files: 9301, bytes: 44 * GB },
    ],
    formats: [{ ext: 'jpg', files: 71830, bytes: 1204 * GB }],
    years: [{ year: 2025, files: 10, bytes: 512 * GB, older: false }, { year: 2026, files: 9, bytes: 440 * GB, older: false }],
    facts: { oldest: { id: 'd1', name: 'scan_1998_03.tif', modified: '1998-03-02T12:00:00Z' }, photos: 84210,
      photos_located: 61204, pages: 212480, ocr_pages: 18902, duplicate_bytes: 186 * GB, unreadable: 41,
      unchanged_bytes: 2.1 * 1024 * GB, unchanged_files: 9000, unchanged_years: 3 },
    sources: [{ id: 's1', name: 'NAS Projekte' }, { id: 's2', name: 'NAS Fotos' }],
  };

  const TREE: TreeLevel = {
    source: 's1', path: '', files: 30, bytes: 100 * GB, more_files: 3, more_bytes: 1 * GB,
    folders: [{ source: 's1', path: 'Fotos', name: 'Fotos', files: 20, bytes: 80 * GB }],
    files_list: [{ id: 'f1', name: 'Backup.zip', ext: 'zip', bytes: 19 * GB, modified: '2024-01-01T00:00:00Z' }],
  };

  it('opens a folder in the tree of biggest folders and files', async () => {
    mockServer({ 'GET /api/admin/overview': OVERVIEW, 'GET /api/admin/status': { jobs: {}, index_docs: 5, handlers: [] },
      'GET /api/admin/overview/tree': TREE });
    show('/admin');
    const folder = await screen.findByRole('button', { name: /Fotos/, expanded: false });
    expect(screen.getByRole('link', { name: 'Backup.zip' })).toHaveAttribute('href', '/dateien/f1');
    expect(screen.getByText('3 weitere Dateien')).toBeInTheDocument();
    expect(screen.getByText('80 %')).toBeInTheDocument();
    await userEvent.setup().click(folder);
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/admin/overview/tree?quelle=s1&pfad=Fotos'))).toBe(true));
    expect(await screen.findAllByRole('link', { name: 'Backup.zip' })).toHaveLength(2);
  });

  it('shows totals, types largest first with "Andere" last, and links a type to its search', async () => {
    mockServer({ 'GET /api/admin/overview': OVERVIEW, 'GET /api/admin/status': { jobs: {}, index_docs: 5, handlers: [] },
      'GET /api/admin/overview/tree': TREE });
    show('/admin');
    expect(await screen.findByRole('heading', { name: 'Was liegt auf meinem NAS?' })).toBeInTheDocument();
    expect(screen.getByText('3,44 TB')).toBeInTheDocument();
    expect(screen.getByText("149'447")).toBeInTheDocument();
    expect(screen.getByText('96 %')).toBeInTheDocument();
    expect(screen.getByText('+38 GB')).toBeInTheDocument();
    expect(screen.getByText('vor allem Fotos')).toBeInTheDocument();
    const kinds = screen.getAllByTitle(/Dateien$/).filter((e) => e.classList.contains('ov-kind')).map((e) => e.textContent?.split(/\d/)[0]);
    expect(kinds).toEqual(['Fotos', 'Videos', 'Andere']); // Musik has no files
    expect(screen.getByTitle(/^Fotos:/)).toHaveAttribute('href', '/?q=' + encodeURIComponent('typ:(jpg ODER heic)'));
    expect(screen.getByText("61'204 von 84'210 Fotos")).toBeInTheDocument();
    expect(screen.getByText('scan_1998_03.tif · 1998')).toBeInTheDocument();
    expect(document.querySelector('.ov-peak')).toHaveTextContent('2025: 512 GB (Spitze)');
  });

  it('switches the bars to file counts and filters by source', async () => {
    mockServer({ 'GET /api/admin/overview': OVERVIEW, 'GET /api/admin/status': { jobs: {}, index_docs: 5, handlers: [] },
      'GET /api/admin/overview/tree': TREE });
    show('/admin');
    await screen.findByText('3,44 TB');
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Anzahl' }));
    const kinds = screen.getAllByTitle(/Dateien$/).filter((e) => e.classList.contains('ov-kind')).map((e) => e.textContent?.split(/\d/)[0]);
    expect(kinds).toEqual(['Fotos', 'Videos', 'Andere']);
    expect(screen.getByTitle(/^Videos:/)).toHaveTextContent("2'904 Dat.");
    await user.click(screen.getByRole('button', { name: /Alle Datenquellen/ }));
    await user.click(await screen.findByText('NAS Fotos'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/admin/overview?quelle=s2'))).toBe(true));
  });
});

describe('overview formats', () => {
  it('formats sizes and shares like the board', () => {
    expect(formatSize(3.44 * 1024 ** 4)).toBe('3,44 TB');
    expect(formatSize(412 * 1024 ** 3)).toBe('412 GB');
    expect(formatSize(1204 * 1024 ** 3)).toBe('1,18 TB');
    expect(formatSize(5 * 1024 ** 2)).toBe('5 MB');
    expect(formatPercent(0.96)).toBe('96 %');
    expect(formatPercent(0.9999)).toBe('99,9 %');
    expect(formatPercent(1)).toBe('100 %');
    expect(typeQuery(['pdf'])).toBe('typ:pdf');
  });
});

describe('formatIn', () => {
  it('says how long until the next run', async () => {
    const { formatIn } = await import('./SourceDetailPage');
    const now = new Date('2026-12-21T10:00:00Z');
    expect(formatIn('2026-12-21T10:12:00Z', now)).toBe('in 12 Min.');
    expect(formatIn('2026-12-21T13:00:00Z', now)).toBe('in 3 Std.');
    expect(formatIn('2026-12-21T09:59:00Z', now)).toBe('gleich');
  });
});
