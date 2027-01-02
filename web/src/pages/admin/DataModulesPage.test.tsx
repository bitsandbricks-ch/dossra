import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DATA_OVERVIEW } from './dataFixtures';
import AdminRoutes from './routes';

type Call = { method: string; url: string; body: unknown };
let calls: Call[] = [];

function mockServer(routes: Record<string, unknown>) {
  calls = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const key = `${method} ${url.split('?')[0]}`;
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

describe('Daten aus Bund und Kantonen', () => {
  it('shows modules, parts with source and access, status, other cantons and the access card', async () => {
    mockServer({ 'GET /api/admin/daten': DATA_OVERVIEW });
    show('/admin/funktionen/daten');
    const ch = await screen.findByRole('region', { name: 'Schweiz' });
    expect(within(ch).getByRole('switch', { name: 'Schweiz' })).toHaveAttribute('aria-checked', 'true');
    expect(within(ch).getByRole('switch', { name: 'Klima' })).toHaveAttribute('aria-checked', 'false');
    expect(within(ch).getByText('eigene Suche')).toBeInTheDocument();
    expect(within(ch).getByText(/2 gespeichert, Stand/)).toBeInTheDocument();
    expect(within(ch).getAllByText('Fair use').length).toBeGreaterThan(0);
    expect(screen.getByText('Funktionen › Daten aus Bund und Kantonen')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Funktionen' })).toHaveClass('active');

    const cantons = screen.getByRole('region', { name: 'Weitere Kantone' });
    expect(within(cantons).getAllByText('folgt')).toHaveLength(9);
    await userEvent.click(within(cantons).getByRole('button', { name: '+ Weitere Kantone anzeigen (1)' }));
    expect(within(cantons).getAllByText('folgt')).toHaveLength(10);

    const access = screen.getByRole('region', { name: 'Zugang je Quelle' });
    expect(within(access).getByText('Anfrage nötig')).toBeInTheDocument();
    expect(within(access).getByText('Amtsblatt SZ')).toBeInTheDocument();
  });

  it('switches a part and reloads; shows terms and fetches on demand', async () => {
    mockServer({
      'GET /api/admin/daten': DATA_OVERVIEW,
      'PUT /api/admin/daten/ch.klima': { key: 'ch.klima', enabled: true },
      'POST /api/admin/daten/ch.ausschreibungen/abfragen': { queued: true },
    });
    show('/admin/funktionen/daten');
    await userEvent.click(await screen.findByRole('switch', { name: 'Klima' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(calls.find((c) => c.method === 'PUT')).toMatchObject({ url: '/api/admin/daten/ch.klima', body: { enabled: true } });

    await userEvent.click(screen.getByRole('button', { name: /^Ausschreibungen/ }));
    expect(screen.getByRole('link', { name: 'Bedingungen lesen' })).toHaveAttribute('href', 'https://example.org/terms');
    await userEvent.click(screen.getByRole('button', { name: 'Jetzt abfragen' }));
    expect(await screen.findByText(/Abfrage eingeplant/)).toBeInTheDocument();
  });

  it('a part of a module that is off cannot be switched on its own', async () => {
    const off = structuredClone(DATA_OVERVIEW);
    off.modules[1].enabled = false;
    off.modules[1].parts[0].enabled = false;
    mockServer({ 'GET /api/admin/daten': off });
    show('/admin/funktionen/daten');
    expect(await screen.findByRole('switch', { name: 'Amtsblatt' })).toBeDisabled();
  });
});
