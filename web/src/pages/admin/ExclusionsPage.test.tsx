import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { HiddenNote } from '../search/SearchPage';
import { excludeHref, searchWords } from '../search/useResultNav';
import type { Exclusion } from './api';
import AdminRoutes from './routes';

type Call = { method: string; url: string; body: unknown };
let calls: Call[] = [];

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

const RULES: Exclusion[] = [
  { id: 'r1', kind: 'ordner', pattern: '99_Archiv/Wettbewerbe', source: null, words: ['Offerte'], enabled: true, files: 1204, examples: [] },
  { id: 'r2', kind: 'typ', pattern: 'bak tmp', source: null, words: [], enabled: false, files: 96, examples: [] },
];

describe('System › Ausschlüsse', () => {
  it('lists rules with when they apply and how many files they cover', async () => {
    mockServer({ 'GET /api/admin/exclusions': { rules: RULES }, 'GET /api/admin/sources': [] });
    show('/admin/ausschluesse');
    expect(await screen.findByText('99_Archiv/Wettbewerbe')).toBeInTheDocument();
    expect(screen.getByText('Offerte')).toBeInTheDocument();
    expect(screen.getByText('Nie in der Suche')).toBeInTheDocument();
    expect(screen.getByText('.bak .tmp')).toBeInTheDocument();
    expect(screen.getByText("1'204")).toBeInTheDocument();
  });

  it('switches a rule off from the list', async () => {
    mockServer({
      'GET /api/admin/exclusions': { rules: RULES }, 'GET /api/admin/sources': [],
      'PATCH /api/admin/exclusions/r1': { ...RULES[0], enabled: false },
    });
    show('/admin/ausschluesse');
    await userEvent.click(await screen.findByRole('switch', { name: /99_Archiv\/Wettbewerbe ausschalten/ }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ enabled: false });
  });

  it('opens the dialog filled in from a search result and saves the rule for those words', async () => {
    mockServer({
      'GET /api/admin/exclusions': { rules: [] }, 'GET /api/admin/sources': [],
      'POST /api/admin/exclusions/preview': { ...RULES[0], kind: 'datei', files: 1, examples: ['Vorlagen/Brief.docx'] },
      'POST /api/admin/exclusions': { ...RULES[0], id: 'r3' },
    });
    show(excludeHref({ path: 'Vorlagen/Brief.docx' }, 'Offerte Fassade -typ:jpg'));
    expect(await screen.findByDisplayValue('Vorlagen/Brief.docx')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /Nur wenn jemand/ })).toBeChecked();
    expect(await screen.findByText(/Betrifft 1 Datei/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/api/admin/exclusions')).toBe(true));
    expect(calls.find((c) => c.url === '/api/admin/exclusions' && c.method === 'POST')?.body).toEqual({
      kind: 'datei', pattern: 'Vorlagen/Brief.docx', source: null, words: ['Offerte', 'Fassade'], enabled: true,
    });
  });
});

describe('search words for a rule', () => {
  it('keeps plain words and drops operators, fields, excluded words and wildcards', () => {
    expect(searchWords('(Holz ODER Beton) Decke NICHT Abbruch -Glas typ:pdf Brüst* "Treppe" Ausnützungsziffer~'))
      .toEqual(['Holz', 'Beton', 'Decke', 'Brüst', 'Treppe', 'Ausnützungsziffer']);
  });
});

describe('note under the search results', () => {
  it('says how many files rules hid and shows them on request', async () => {
    const onShow = vi.fn();
    const { rerender } = render(<HiddenNote hidden={14} by={['99_Archiv/Wettbewerbe']} showing={false} onShow={onShow} onHide={() => {}} />);
    expect(screen.getByText(/14 Dateien durch Regeln ausgeblendet \(99_Archiv\/Wettbewerbe\)/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Trotzdem zeigen' }));
    expect(onShow).toHaveBeenCalled();
    rerender(<HiddenNote hidden={0} by={[]} showing={false} onShow={onShow} onHide={() => {}} />);
    expect(screen.queryByText(/ausgeblendet/)).not.toBeInTheDocument();
    rerender(<HiddenNote hidden={0} by={[]} showing onShow={onShow} onHide={() => {}} />);
    expect(screen.getByRole('button', { name: 'Wieder ausblenden' })).toBeInTheDocument();
  });
});
