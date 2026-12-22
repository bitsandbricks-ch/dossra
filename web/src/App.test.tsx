import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { App } from './App';
import { mockFetch } from './test/render';

const ME = { id: 'u1', email: 'lea@muster-architektur.ch', name: 'Lea Muster', role: 'member', nas_groups: ['projekte'], office: 'Muster Architektur AG' };
const OVERVIEW = { office: 'Muster Architektur AG', files: 31204, indexed: 31000, pending: 204, errors: 0, last_sync: null, sources: 1, source_problems: 0, alerts: [], projects: [] };

afterEach(() => vi.unstubAllGlobals());

const renderApp = (url = '/') => render(<MemoryRouter initialEntries={[url]}><App /></MemoryRouter>);

describe('sign-in', () => {
  it('shows the sign-in page when nobody is signed in, and the shell after signing in', async () => {
    let signedIn = false;
    const calls = mockFetch({
      '/api/auth/me': () => (signedIn ? ME : new Response('{"detail":"Bitte anmelden."}', { status: 401 })),
      '/api/auth/login': () => ((signedIn = true), ME),
      '/api/overview': OVERVIEW,
    });
    renderApp();
    await userEvent.type(await screen.findByLabelText(/E-Mail/), 'lea@muster-architektur.ch');
    await userEvent.type(screen.getByLabelText(/Passwort/), 'geheim-genug');
    await userEvent.click(screen.getByRole('button', { name: 'Anmelden' }));

    expect(await screen.findByRole('navigation', { name: 'Bereiche' })).toBeInTheDocument();
    expect(screen.getByText('Muster Architektur AG')).toBeInTheDocument();
    expect(await screen.findByText(/Index 31'000 Dateien/)).toBeInTheDocument();
    const login = calls.find((c) => c.url.pathname === '/api/auth/login')!;
    expect(JSON.parse(String(login.init?.body))).toEqual({ email: 'lea@muster-architektur.ch', password: 'geheim-genug' });
  });

  it('shows the server message when the password is wrong', async () => {
    mockFetch({
      '/api/auth/me': () => new Response('{}', { status: 401 }),
      '/api/auth/login': () => new Response('{"detail":"E-Mail oder Passwort stimmt nicht."}', { status: 401 }),
    });
    renderApp();
    await userEvent.type(await screen.findByLabelText(/E-Mail/), 'lea@muster-architektur.ch');
    await userEvent.type(screen.getByLabelText(/Passwort/), 'falsch');
    await userEvent.click(screen.getByRole('button', { name: 'Anmelden' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('E-Mail oder Passwort stimmt nicht.');
  });
});

describe('search without NAS groups', () => {
  it('tells an admin without NAS groups why nothing is found, and where to fix it', async () => {
    mockFetch({ '/api/auth/me': { ...ME, role: 'admin', nas_groups: [] }, '/api/overview': OVERVIEW });
    renderApp('/?q=a*');
    expect(await screen.findByText(/keine NAS-Gruppe zugeordnet/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'System › Personen' })).toHaveAttribute('href', '/admin/personen');
  });
});

describe('page refresh', () => {
  it('draws the shell at once from the last known user, without a loading screen', async () => {
    sessionStorage.setItem('dossra.me', JSON.stringify(ME));
    let answer: (r: Response) => void = () => {};
    mockFetch({ '/api/auth/me': () => new Promise<Response>((r) => { answer = r; }), '/api/overview': OVERVIEW });
    renderApp();
    expect(screen.getByRole('navigation', { name: 'Bereiche' })).toBeInTheDocument(); // before /me has answered
    answer(new Response(JSON.stringify(ME), { status: 200, headers: { 'Content-Type': 'application/json' } }));
  });

  it('forgets the cached user when the session has ended', async () => {
    sessionStorage.setItem('dossra.me', JSON.stringify(ME));
    mockFetch({ '/api/auth/me': () => new Response('{}', { status: 401 }) });
    renderApp();
    expect(await screen.findByLabelText(/E-Mail/)).toBeInTheDocument();
    expect(sessionStorage.getItem('dossra.me')).toBeNull();
  });
});

describe('shell', () => {
  it('hides the System section from people who are not admins', async () => {
    mockFetch({ '/api/auth/me': ME, '/api/overview': OVERVIEW });
    renderApp();
    const rail = await screen.findByRole('navigation', { name: 'Bereiche' });
    expect(within(rail).getByRole('link', { name: /Projekte/ })).toBeInTheDocument();
    expect(within(rail).queryByRole('link', { name: /System/ })).not.toBeInTheDocument();
  });

  it('shows System to admins', async () => {
    mockFetch({ '/api/auth/me': { ...ME, role: 'admin' }, '/api/overview': OVERVIEW });
    renderApp('/admin');
    expect(await screen.findByRole('link', { name: /System/ })).toBeInTheDocument();
  });

  it('shows the NAS status in the header, and when a source failed', async () => {
    mockFetch({ '/api/auth/me': ME, '/api/overview': OVERVIEW });
    renderApp('/projekte');
    expect(await screen.findByText('NAS verbunden')).toBeInTheDocument();
    vi.unstubAllGlobals();
    mockFetch({ '/api/auth/me': ME, '/api/overview': { ...OVERVIEW, source_problems: 1 } });
    renderApp('/projekte');
    expect(await screen.findByText('NAS gestört')).toBeInTheDocument();
  });

  it('has the search bar on Grundlagen; Enter there opens the search page', async () => {
    mockFetch({ '/api/auth/me': ME, '/api/overview': OVERVIEW, '/api/projects': [], '/api/search': { query: 'Holz', documents: 0, pages: 0, took_ms: 1, error: null, hits: [], norms: [], scope: null, offset: 0, limit: 20 } });
    renderApp('/grundlagen');
    await userEvent.type(await screen.findByRole('combobox', { name: 'Suche im Büroarchiv' }), 'Holz{Enter}');
    expect(await screen.findByText('Nicht gefunden')).toBeInTheDocument();
  });

  it('shows only the search field, no filter pills, on Grundlagen', async () => {
    mockFetch({ '/api/auth/me': ME, '/api/overview': OVERVIEW });
    renderApp('/grundlagen');
    expect(await screen.findByRole('combobox', { name: 'Suche im Büroarchiv' })).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Filter' })).not.toBeInTheDocument();
  });

  it('puts the cursor in the search field with ⌘K', async () => {
    mockFetch({ '/api/auth/me': ME, '/api/overview': OVERVIEW });
    renderApp('/grundlagen');
    const field = await screen.findByRole('combobox', { name: 'Suche im Büroarchiv' });
    expect(field).not.toHaveFocus();
    await userEvent.keyboard('{Meta>}k{/Meta}');
    expect(field).toHaveFocus();
  });

  it('has no search bar on Projekte; ⌘K there opens the search page', async () => {
    mockFetch({ '/api/auth/me': ME, '/api/overview': OVERVIEW, '/api/projects': [] });
    renderApp('/projekte');
    await screen.findByRole('navigation', { name: 'Bereiche' });
    expect(screen.queryByRole('combobox', { name: 'Suche im Büroarchiv' })).not.toBeInTheDocument();
    await userEvent.keyboard('{Meta>}k{/Meta}');
    expect(await screen.findByRole('combobox', { name: 'Suche im Büroarchiv' })).toHaveFocus();
  });

  it('answers unknown addresses with "nicht gefunden"', async () => {
    mockFetch({ '/api/auth/me': ME, '/api/overview': OVERVIEW });
    renderApp('/gibt-es-nicht');
    expect(await screen.findByText(/Diese Seite gibt es nicht/)).toBeInTheDocument();
  });
});

describe('privat mode', () => {
  it('shows the home rail and the Start page at /', async () => {
    mockFetch({
      '/api/auth/me': { ...ME, office: 'Zuhause · Familien-NAS', mode: 'privat' },
      '/api/overview': OVERVIEW,
      '/api/home/start': () => new Response('{"detail":"x"}', { status: 500 }),
      '/api/home/zuhause': { address: null, found: false, facts: [], note: null },
    });
    renderApp('/');
    const rail = await screen.findByRole('navigation', { name: 'Bereiche' });
    for (const label of ['Start', 'Suche', 'Dateien', 'Fotos', 'Steuern', 'Fristen', 'Grundlagen']) {
      expect(rail).toHaveTextContent(label);
    }
    expect(rail).not.toHaveTextContent('Normen');
    expect(screen.getByText('Zuhause · Familien-NAS')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Datei, Foto, Rechnung oder Stichwort')).toBeInTheDocument();
    expect(await screen.findByText('Dossra · Privat')).toBeInTheDocument();
  });
});
