import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import type { StartData } from '../../api';
import { formatWhen } from '../../format';
import { recentInfo, rememberHits, rememberSearch } from '../../shell/TypeAhead';
import { mockFetch, renderAt } from '../../test/render';
import { dative, greeting, StartView } from './StartView';

const DATA: StartData = {
  name: 'Lea',
  files: 31204,
  projects_total: 42,
  opened: [{ id: 'd1', name: 'baubeschrieb.pdf', title: 'Baubeschrieb MFH Lindenhof', ext: 'pdf', folder: '03_Bauprojekt',
    project: { id: 'p1', number: '2205' }, opened: new Date(Date.now() - 20 * 60000).toISOString() }],
  saved: [
    { id: 's1', name: 'Brandschutz Holzbau', query: 'Brandschutz Holzbau', types: [], scope: 'buero', group_name: null, project: null, mine: false, new: 3 },
    { id: 's2', name: 'Meine Protokolle', query: 'Protokoll', types: ['word'], scope: 'privat', group_name: null, project: null, mine: true, new: 0 },
  ],
  news: { alerts: [{ id: 'a1', title: 'BSV 2026 ersetzt VKF 2015', kind: 'norm_replaced', created: '2026-12-20T08:00:00Z' }],
    new_files: 42, new_in_mine: 18, scans_without_text: 3, scan_folders: ['02_Bewilligung'], first_scan: 'd9' },
  projects: [{ id: 'p1', number: '2205', name: 'MFH Lindenhof', phase: 'Ausführung', new: 12 },
    { id: 'p3', number: '2402', name: 'Kindergarten Am Bach', phase: 'Wettbewerb', new: 0 }],
};

function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname + loc.search}</div>;
}

function renderStart() {
  return renderAt(
    <Routes>
      <Route path="*" element={<><StartView onSearch={() => undefined} /><Where /></>} />
    </Routes>,
    '/',
  );
}

beforeEach(() => localStorage.clear());

describe('Start page', () => {
  it('greets by name and shows what the person may search', async () => {
    mockFetch({ '/api/start': DATA });
    renderStart();
    expect(await screen.findByRole('heading', { name: /, Lea$/ })).toBeInTheDocument();
    const line = screen.getByRole('heading').nextElementSibling!.textContent;
    expect(line).toMatch(/ · 31'204 Dateien in 42 Projekten durchsuchbar$/);
  });

  it('lists recent searches with when and how many files, and repeats them', async () => {
    rememberSearch('Holzelementbau UND "Brandschutz"');
    rememberHits('Holzelementbau UND "Brandschutz"', 24);
    mockFetch({ '/api/start': DATA });
    renderStart();
    const card = (await screen.findByText('Zuletzt gesucht')).closest('section')!;
    expect(within(card).getByText('UND')).toHaveClass('op');
    expect(within(card).getByText(/gerade eben · 24 Treffer/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('link', { name: /Wiederholen/ }));
    expect(screen.getByTestId('where').textContent).toBe('/?q=Holzelementbau+UND+%22Brandschutz%22');
  });

  it('shows opened files, saved searches with new files, Meldungen and projects', async () => {
    const calls = mockFetch({ '/api/start': DATA, '/api/saved-searches/s1/seen': () => new Response(null, { status: 204 }) });
    renderStart();
    const opened = (await screen.findByText('Zuletzt geöffnet')).closest('section')!;
    expect(await within(opened).findByRole('link', { name: /Baubeschrieb MFH Lindenhof.*2205 · 03_Bauprojekt.*vor 20 Min\./ }))
      .toHaveAttribute('href', '/dateien/d1');

    const saved = screen.getByText('Gemerkte Suchen').closest('section')!;
    expect(within(saved).getByText('3 neu')).toBeInTheDocument();
    expect(within(saved).queryByText('0 neu')).not.toBeInTheDocument();
    await userEvent.click(within(saved).getByRole('link', { name: /Brandschutz Holzbau/ }));
    expect(calls.some((c) => c.url.pathname === '/api/saved-searches/s1/seen' && c.init?.method === 'POST')).toBe(true);

    const news = screen.getByText('Meldungen').closest('section')!;
    expect(within(news).getByText('3')).toHaveClass('start-count');
    expect(within(news).getByText('42 neue Dateien im Archiv')).toBeInTheDocument();
    expect(within(news).getByText('davon 18 in deinen Projekten')).toBeInTheDocument();
    expect(within(news).getByRole('link', { name: /3 Scans ohne lesbaren Text/ })).toHaveAttribute('href', '/dateien/d9');

    const projects = screen.getByText('Meine Projekte').closest('section')!;
    expect(within(projects).getByRole('link', { name: '2205 MFH Lindenhof, Ausführung, 12 neue Dateien' })).toHaveAttribute('href', '/projekte/p1');
    expect(within(projects).getByText('keine neuen')).toBeInTheDocument();
  });

  it('says so when there is nothing yet', async () => {
    mockFetch({ '/api/start': { ...DATA, opened: [], saved: [], projects: [],
      news: { alerts: [], new_files: 0, new_in_mine: 0, scans_without_text: 0, scan_folders: [], first_scan: null } } });
    renderStart();
    expect(await screen.findByText('Noch keine Datei geöffnet.')).toBeInTheDocument();
    expect(screen.getByText('Noch keine Suchen auf diesem Computer.')).toBeInTheDocument();
    expect(screen.getByText('Nichts Neues.')).toBeInTheDocument();
  });

  it('runs a search tip', async () => {
    const onSearch = vi.fn();
    mockFetch({ '/api/start': DATA });
    renderAt(<StartView onSearch={onSearch} />, '/');
    await userEvent.click(await screen.findByRole('button', { name: 'projekt:2205' }));
    expect(onSearch).toHaveBeenCalledWith('projekt:2205');
  });
});

describe('start page helpers', () => {
  it('names projects in the dative', () => {
    expect(dative('Projekte')).toBe('Projekten');
    expect(dative('Aufträge')).toBe('Aufträgen');
    expect(dative('Mandanten')).toBe('Mandanten');
  });

  it('greets by the time of day', () => {
    expect(greeting(new Date(2026, 11, 22, 7))).toBe('Guten Morgen');
    expect(greeting(new Date(2026, 11, 22, 12))).toBe('Guten Tag');
    expect(greeting(new Date(2026, 11, 22, 19))).toBe('Guten Abend');
  });

  it('says when, like the board', () => {
    const now = new Date(2026, 11, 22, 12, 0);
    expect(formatWhen(new Date(2026, 11, 22, 11, 40).toISOString(), now)).toBe('vor 20 Min.');
    expect(formatWhen(new Date(2026, 11, 22, 9, 12).toISOString(), now)).toBe('heute 09:12');
    expect(formatWhen(new Date(2026, 11, 21, 18, 0).toISOString(), now)).toBe('gestern');
    expect(formatWhen(new Date(2026, 11, 18, 10, 0).toISOString(), now)).toBe('Fr 18.12.');
    expect(formatWhen(new Date(2026, 10, 2, 10, 0).toISOString(), now)).toBe('02.11.2026');
  });

  it('keeps hit counts only for recent searches', () => {
    rememberHits('nie gesucht', 5);
    expect(recentInfo()['nie gesucht']).toBeUndefined();
    rememberSearch('Fenster');
    rememberHits('Fenster', 9);
    expect(recentInfo().Fenster.hits).toBe(9);
  });
});
