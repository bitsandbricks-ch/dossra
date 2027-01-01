/** System › Funktionen (board "Idee 12") and the setup step (board "Idee 19") in the whole app. */
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { App } from './App';
import { dative, DEFAULT_FEATURES, type Features } from './features';
import { joinGerman } from './pages/admin/FeaturesPage';
import { MemoryRouter } from 'react-router-dom';
import { mockFetch } from './test/render';

const renderAt = (ui: ReactElement, url: string) => render(<MemoryRouter initialEntries={[url]}>{ui}</MemoryRouter>);

const OVERVIEW = { office: 'Muster Architektur AG', files: 10, indexed: 10, pending: 0, errors: 0, last_sync: null, sources: 1, source_problems: 0, alerts: [], projects: [] };

function me(features: Partial<Features>, role = 'admin') {
  return {
    id: 'u1', email: 'lea@muster-architektur.ch', name: 'Lea Muster', role, nas_groups: ['projekte'], office: 'Muster Architektur AG',
    features: { ...DEFAULT_FEATURES, ...features },
  };
}

const TREUHAND: Features = {
  preset: 'treuhand',
  content: { text: true, ocr: true, photos: false, videos: false, plans: false, music: false },
  areas: { projects: true, norms: false, parcels: false, questions: true, duplicates: true, notes: true, feed: true },
  labels: { project: 'Mandant', projects: 'Mandanten', new_project: 'Neuer Mandant' },
  setup_done: true,
};

const STATE = { ...DEFAULT_FEATURES, presets: { treuhand: TREUHAND, architektur: DEFAULT_FEATURES } };

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

const rail = async () => within(await screen.findByRole('navigation', { name: 'Bereiche' }));

describe('areas and labels', () => {
  it('hides switched-off areas from the rail and renames projects', async () => {
    mockFetch({ '/api/auth/me': me(TREUHAND, 'member'), '/api/overview': OVERVIEW });
    renderAt(<App />, '/');
    const r = await rail();
    expect(r.getByText('Mandanten')).toBeInTheDocument();
    expect(r.queryByText('Projekte')).not.toBeInTheDocument();
    expect(r.queryByText('Normen')).not.toBeInTheDocument();
    expect(r.queryByText('Meldungen')).not.toBeInTheDocument();
  });

  it('a switched-off area says so instead of showing its page', async () => {
    mockFetch({ '/api/auth/me': me(TREUHAND, 'member'), '/api/overview': OVERVIEW });
    renderAt(<App />, '/normen');
    expect(await screen.findByText(/ist in diesem Büro ausgeschaltet/)).toBeInTheDocument();
  });
});

describe('setup step', () => {
  it('sends an admin to the setup once and saves the chosen preset', async () => {
    let features: Features = { ...DEFAULT_FEATURES, setup_done: false };
    const calls = mockFetch({
      '/api/auth/me': () => me(features),
      '/api/overview': OVERVIEW,
      '/api/admin/features': (_url: URL, init?: RequestInit) => {
        if (init?.method === 'PUT') features = { ...TREUHAND };
        return { ...features, presets: STATE.presets };
      },
    });
    renderAt(<App />, '/');
    expect(await screen.findByRole('heading', { name: 'Wofür nutzt du Dossra?' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('radio', { name: /Treuhand und Verwaltung/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Weiter' }));
    const put = await waitFor(() => calls.find((c) => c.init?.method === 'PUT')!);
    expect(JSON.parse(String(put.init?.body))).toEqual({ preset: 'treuhand' });
    expect((await rail()).getByText('Mandanten')).toBeInTheDocument();
  });

  it('members never see the setup', async () => {
    mockFetch({ '/api/auth/me': me({ setup_done: false }, 'member'), '/api/overview': OVERVIEW });
    renderAt(<App />, '/');
    await rail();
    expect(screen.queryByRole('heading', { name: 'Wofür nutzt du Dossra?' })).not.toBeInTheDocument();
  });
});

describe('System › Funktionen', () => {
  it('switches an area at once and asks before switching content off', async () => {
    const calls = mockFetch({
      '/api/auth/me': me({}),
      '/api/overview': OVERVIEW,
      '/api/admin/features': (_url: URL, init?: RequestInit) =>
        init?.method === 'PUT' ? { ...STATE, ...JSON.parse(String(init.body)), preset: 'eigene', reread: [] } : STATE,
    });
    renderAt(<App />, '/admin/funktionen');
    const norms = await screen.findByRole('switch', { name: 'Normen und Gesetze' });
    expect(norms).toHaveAttribute('aria-checked', 'true');
    await userEvent.click(norms);
    await waitFor(() => expect(calls.filter((c) => c.init?.method === 'PUT')).toHaveLength(1));
    expect(JSON.parse(String(calls.find((c) => c.init?.method === 'PUT')!.init?.body))).toEqual({ areas: { norms: false } });

    await userEvent.click(screen.getByRole('switch', { name: 'Texterkennung (OCR)' }));
    expect(await screen.findByText(/behält im Index nur Name und Ordner/)).toBeInTheDocument();
    expect(calls.filter((c) => c.init?.method === 'PUT')).toHaveLength(1);
    await userEvent.click(screen.getByRole('button', { name: 'Ausschalten' }));
    await waitFor(() => expect(calls.filter((c) => c.init?.method === 'PUT')).toHaveLength(2));
  });

  it('shows the rail as it will be', async () => {
    mockFetch({ '/api/auth/me': me({}), '/api/overview': OVERVIEW, '/api/admin/features': { ...TREUHAND, presets: STATE.presets } });
    renderAt(<App />, '/admin/funktionen');
    const preview = await screen.findByRole('region', { name: 'So sieht es dann aus' });
    expect(preview).toHaveTextContent('Seitenleiste mit Suche, Dateien, Tags, Merkliste und Mandanten.');
    expect(preview).toHaveTextContent('Normen in der Suche fällt weg.');
    expect(screen.getByRole('radio', { name: /Treuhand und Verwaltung/ })).toHaveAttribute('aria-checked', 'true');
  });
});

it('joins German lists', () => {
  expect(joinGerman(['A'])).toBe('A');
  expect(joinGerman(['A', 'B', 'C'])).toBe('A, B und C');
});

it('builds the dative plural for "Neu in meinen …"', () => {
  expect(dative('Projekte')).toBe('Projekten');
  expect(dative('Aufträge')).toBe('Aufträgen');
  expect(dative('Mandanten')).toBe('Mandanten');
});
