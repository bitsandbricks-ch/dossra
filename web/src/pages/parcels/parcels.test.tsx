/** Grundstücke page and its search bar against a fake server (fetch is replaced; no network). */
import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider, useAuth } from '../../auth';
import { ParcelSearchBar } from './ParcelSearchBar';
import ParcelsRoutes from './routes';
import { rangeLabel, swiss, type ParcelDetail, type ParcelRow } from './api';

type Handler = (url: URL) => unknown;
let routes: Record<string, Handler>;
let calls: URL[];

const ME = { id: 'u1', email: 'lea@example.ch', name: 'Lea Muster', role: 'admin', nas_groups: ['projekte'], office: 'Muster Architektur AG' };

const ROWS: ParcelRow[] = [
  { id: 'a', egrid: 'CH1', canton: 'ZG', municipality: 'Oberägeri', number: '1234', label: 'Oberägeri 1234', address: 'Lindenstrasse 12',
    zone: 'W3', area_m2: 1240, year: 1962, lat: 47.1, lon: 8.6, project: { id: 'p1', number: '2205', name: 'MFH Lindenhof' } },
  { id: 'b', egrid: 'CH2', canton: 'SZ', municipality: 'Ingenbohl', number: '3155', label: 'Ingenbohl 3155', address: 'Gersauerstrasse 22',
    zone: 'W2', area_m2: 820, year: 2001, lat: 47.0, lon: 8.6, project: null },
];

function detail(row: ParcelRow): ParcelDetail {
  return {
    ...row, bfs_nr: 1706, zone_text: 'W3 · AZ 0.60', noise_level: 'ES II', oereb_note: 'keine weitere Einschränkung',
    source: 'Demodaten (erfunden)', fetched_at: '2026-12-21T10:00:00Z',
    buildings: [{ egid: 190123456, address: row.address, year: row.year, dwellings: 6, category: null, heating: null }],
    projects: row.project ? [{ ...row.project, status: 'aktiv' }] : [],
    grundbuch: {
      blatt: `${row.municipality} GB ${row.number}`,
      owner_lookup: row.canton === 'ZG' ? { label: 'Eigentümerauskunft Kanton ZG öffnen', url: 'https://www.zugmap.ch/', note: null } : null,
      extracts: row.project ? [{ id: 'd1', name: 'Grundbuchauszug 1234.pdf', path: 'Projekte/2205/Grundbuchauszug 1234.pdf', mtime: null }] : [],
    },
  };
}

beforeEach(() => {
  calls = [];
  routes = {
    'GET /api/auth/me': () => ME,
    'GET /api/grundstuecke': () => ({ total: 2, items: ROWS, query: { kind: 'text', text: '' }, online: null }),
    'GET /api/grundstuecke/optionen': () => ({
      cantons: [{ value: 'SZ', count: 1 }, { value: 'ZG', count: 1 }],
      municipalities: [{ value: 'Ingenbohl', canton: 'SZ', count: 1 }, { value: 'Oberägeri', canton: 'ZG', count: 1 }],
      zones: [{ value: 'W2', count: 1 }, { value: 'W3', count: 1 }],
    }),
    'GET /api/grundstuecke/a': () => detail(ROWS[0]),
    'GET /api/grundstuecke/b': () => detail(ROWS[1]),
  };
  vi.stubGlobal('fetch', vi.fn(async (input: string) => {
    const url = new URL(input, 'http://dossra.test');
    calls.push(url);
    const handler = routes[`GET ${url.pathname}`];
    if (!handler) return new Response(JSON.stringify({ detail: 'Nicht gefunden.' }), { status: 404 });
    return new Response(JSON.stringify(handler(url)), { status: 200 });
  }));
});
afterEach(() => vi.unstubAllGlobals());

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

function SignedIn() {
  return useAuth().user ? <><ParcelSearchBar /><ParcelsRoutes /><Where /></> : null;
}

function show(path: string) {
  return render(
    <MantineProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/grundstuecke/*" element={<SignedIn />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </MantineProvider>,
  );
}

describe('Grundstücke', () => {
  it('lists parcels and shows the first one with its Grundbuch card', async () => {
    show('/grundstuecke');
    expect(await screen.findByText('2 Grundstücke')).toBeInTheDocument();
    const table = screen.getByRole('table');
    expect(within(table).getByText('Oberägeri 1234')).toBeInTheDocument();
    expect(within(table).getByText("1'240")).toBeInTheDocument();
    expect(await screen.findByText('Oberägeri 1234 · Lindenstrasse 12')).toBeInTheDocument();
    expect(screen.getByText('EGID 190 123 456 · 1962 · 6 Whg.')).toBeInTheDocument();
    expect(screen.getByText('ES II · sonst keine Einschränkung')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Alle Daten' })).toHaveAttribute('href', '/projekte/p1/grundstueck');
    expect(screen.getByRole('link', { name: 'Neues Projekt hier' }).getAttribute('href')).toContain('egrid=CH1');
    expect(screen.getByRole('link', { name: /Eigentümerauskunft Kanton ZG öffnen/ })).toHaveAttribute('href', 'https://www.zugmap.ch/');
    expect(screen.getByRole('link', { name: 'Grundbuchauszug 1234.pdf' })).toHaveAttribute('href', '/dateien/d1');
  });

  it('selects another parcel; without a project "Alle Daten" is disabled', async () => {
    show('/grundstuecke');
    await userEvent.click(await screen.findByText('Ingenbohl 3155'));
    expect(await screen.findByText('Ingenbohl 3155 · Gersauerstrasse 22')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Alle Daten' })).toBeDisabled();
    expect(screen.getByTestId('where').textContent).toContain('sel=b');
  });

  it('offers parcels with the same number in other cantons', async () => {
    const candidates = [
      { egrid: 'CH298373769556', canton: 'AG', municipality: 'Birmenstorf', number: '877' },
      { egrid: 'CH414023227702', canton: 'SZ', municipality: 'Ingenbohl', number: '877' },
    ];
    routes['GET /api/grundstuecke'] = () => ({
      total: 0, items: [], query: { kind: 'text', text: '877' }, online: { found: false, note: null, candidates, more: true },
    });
    show('/grundstuecke?q=877');
    const card = await screen.findByRole('region', { name: 'In den öffentlichen Registern' });
    expect(within(card).getByText('Birmenstorf 877')).toBeInTheDocument();
    expect(within(card).getByText(/Wähle oben einen Kanton/)).toBeInTheDocument();
    expect(screen.queryByText(/Kein Grundstück gefunden/)).not.toBeInTheDocument();
    await userEvent.click(within(card).getByRole('link', { name: 'Ingenbohl 877' }));
    expect(screen.getByTestId('where').textContent).toBe('/grundstuecke?q=CH414023227702');
  });

  it('passes the search and filters to the server and the Excel link', async () => {
    show('/grundstuecke?q=Lindenstrasse&kanton=ZG,SZ&zone=W2,W3&flaeche=800-2000');
    await screen.findByText('2 Grundstücke');
    const last = calls.filter((u) => u.pathname === '/api/grundstuecke').at(-1)!;
    expect(last.searchParams.get('q')).toBe('Lindenstrasse');
    expect(last.searchParams.get('kanton')).toBe('ZG,SZ');
    expect(last.searchParams.get('flaeche')).toBe('800-2000');
    expect(screen.getByRole('link', { name: 'Als Excel' }).getAttribute('href')).toContain('/api/grundstuecke/export.xlsx?q=Lindenstrasse');
    // Applied filters are green pills with ×; × removes the filter from the address.
    expect(screen.getByRole('button', { name: 'Kanton: ZG, SZ' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Fläche: 800–2000 m²' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Filter Zone entfernen' }));
    await waitFor(() => expect(screen.getByTestId('where').textContent).not.toContain('zone='));
  });

  it('searches from the field', async () => {
    show('/grundstuecke');
    await screen.findByText('2 Grundstücke');
    await userEvent.type(screen.getByRole('textbox', { name: 'Grundstück suchen' }), 'CH607465170666{Enter}');
    await waitFor(() => expect(screen.getByTestId('where').textContent).toContain('q=CH607465170666'));
  });

  it('says when nothing was found, with the online note', async () => {
    routes['GET /api/grundstuecke'] = () => ({ total: 0, items: [], query: { kind: 'egrid', text: 'CH9' },
      online: { found: false, note: 'Online-Abfragen sind ausgeschaltet.' } });
    show('/grundstuecke?q=CH9');
    expect(await screen.findByText(/Kein Grundstück gefunden\. Online-Abfragen sind ausgeschaltet\./)).toBeInTheDocument();
  });
});

describe('formatting', () => {
  it('uses Swiss thousands separators and range labels', () => {
    expect(swiss(31204)).toBe("31'204");
    expect(rangeLabel('800-2000', 'm²')).toBe('800–2000 m²');
    expect(rangeLabel('1950-', '')).toBe('ab 1950');
    expect(rangeLabel('-1949', '')).toBe('bis 1949');
  });
});

describe('map', () => {
  it('offers geo.admin.ch (default) and OpenStreetMap as background', async () => {
    show('/grundstuecke?ansicht=karte');
    const group = await screen.findByRole('group', { name: 'Hintergrundkarte' });
    expect(within(group).getByRole('button', { name: 'geo.admin.ch' })).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(within(group).getByRole('button', { name: 'OpenStreetMap' }));
    await waitFor(() => expect(screen.getByTestId('where').textContent).toContain('karte=osm'));
    expect(within(group).getByRole('button', { name: 'OpenStreetMap' })).toHaveAttribute('aria-pressed', 'true');
  });
});
