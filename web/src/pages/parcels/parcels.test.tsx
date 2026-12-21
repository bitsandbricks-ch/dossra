/** Grundstücke page and its search bar against a fake server (fetch is replaced; no network). */
import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider, useAuth } from '../../auth';
import { ParcelSearchBar } from './ParcelSearchBar';
import { ImportsCard } from './ImportsCard';
import ParcelsRoutes from './routes';
import { parcelTooltip } from './ParcelMap';
import { rangeLabel, swiss, type MapParcel, type ParcelDetail, type ParcelRow } from './api';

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
  vi.stubGlobal('fetch', vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://dossra.test');
    calls.push(url);
    const handler = routes[`${init?.method ?? 'GET'} ${url.pathname}`];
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
    expect(screen.getByRole('link', { name: 'Alle Daten' })).toHaveAttribute('href', '/grundstuecke/a');
    expect(screen.getByRole('link', { name: /Denkmalschutz und Inventare/ })).toHaveAttribute('href', '/grundstuecke/a#inventare');
    expect(screen.getByRole('link', { name: 'Neues Projekt hier' }).getAttribute('href')).toContain('egrid=CH1');
    expect(screen.getByRole('link', { name: /Eigentümerauskunft Kanton ZG öffnen/ })).toHaveAttribute('href', 'https://www.zugmap.ch/');
    expect(screen.getByRole('link', { name: 'Grundbuchauszug 1234.pdf' })).toHaveAttribute('href', '/dateien/d1');
  });

  it('selects another parcel; "Alle Daten" also works without a project', async () => {
    show('/grundstuecke');
    await userEvent.click(await screen.findByText('Gersauerstrasse 22'));
    expect(await screen.findByText('Ingenbohl 3155 · Gersauerstrasse 22')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Alle Daten' })).toHaveAttribute('href', '/grundstuecke/b');
    expect(screen.getByTestId('where').textContent).toContain('sel=b');
  });

  it('opens the details page from the parcel name', async () => {
    show('/grundstuecke');
    expect(await screen.findByRole('link', { name: 'Ingenbohl 3155' })).toHaveAttribute('href', '/grundstuecke/b');
  });

  it('lists the parcels of a place and stores one when it is opened', async () => {
    const free = { ...ROWS[1], id: null, zone: null };
    routes['GET /api/grundstuecke'] = () => ({
      total: 2, items: [ROWS[0], free], query: { kind: 'text', text: 'Brunnen' }, online: { found: false, note: null },
      place: { name: 'Brunnen', canton: 'SZ', of: 'Ingenbohl', size_m: 800, others: ['Brunnen VS'], truncated: false },
    });
    routes['POST /api/grundstuecke/holen'] = () => detail(ROWS[1]);
    show('/grundstuecke?q=Brunnen');
    expect(await screen.findByText(/rund um das Zentrum von Brunnen \(Ingenbohl SZ\)/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Brunnen VS' })).toHaveAttribute('href', '/grundstuecke?q=Brunnen%20VS');
    const searches = () => calls.filter((u) => u.pathname === '/api/grundstuecke').length;
    expect(searches()).toBe(1);
    await userEvent.click(screen.getByText('Gersauerstrasse 22'));
    expect(await screen.findByText('Ingenbohl 3155 · Gersauerstrasse 22')).toBeInTheDocument();
    expect(screen.getByTestId('where').textContent).toContain('sel=b');
    // The list is searched again, so the stored parcel shows without reloading the page.
    await waitFor(() => expect(searches()).toBe(2));
  });

  it('stores a parcel of a place and opens its page when its name is clicked', async () => {
    const free = { ...ROWS[1], id: null, zone: null };
    routes['GET /api/grundstuecke'] = () => ({
      total: 2, items: [ROWS[0], free], query: { kind: 'text', text: 'Brunnen' }, online: { found: false, note: null },
      place: { name: 'Brunnen', canton: 'SZ', of: 'Ingenbohl', size_m: 800, others: [], truncated: false },
    });
    routes['POST /api/grundstuecke/holen'] = () => detail(ROWS[1]);
    show('/grundstuecke?q=Brunnen');
    await userEvent.click(await screen.findByRole('button', { name: 'Ingenbohl 3155' }));
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/grundstuecke/b'));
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

describe('one parcel', () => {
  it('shows all buildings and a section per module; missing data says so and links the source', async () => {
    routes['GET /api/grundstuecke/a'] = () => ({
      ...detail(ROWS[0]), e: 2687420, n: 1220315,
      buildings: [
        { egid: 190123456, address: 'Lindenstrasse 12', year: 1962, dwellings: 6, category: 'Wohngebäude', heating: 'Holz' },
        { egid: 190123457, address: 'Lindenstrasse 12a', year: 1990, dwellings: null, category: 'Sonderbau', heating: null },
      ],
    });
    const part = { name: 'Teil', source: 'BAK', error: null, items: [], total: 0, scope: null, note: null, fetched_at: '2026-12-21T10:00:00Z' };
    routes['GET /api/grundstuecke/a/daten'] = () => ({
      running: false,
      sections: [
        { key: 'baugesuche', parts: [{ ...part, key: 'ch.baugesuche', status: 'fehlt' }] },
        { key: 'ausschreibungen', parts: [{ ...part, key: 'ch.ausschreibungen', status: 'da', scope: 'Kanton ZG', total: 43,
          items: [{ title: 'Neubau Schulhaus', summary: 'Gemeinde Musterdorf', kind: 'Ausschreibung', url: 'https://www.simap.ch/x', published: '2026-12-14' }] }] },
        { key: 'inventare', parts: [{ ...part, key: 'ch.inventare', status: 'da' }] },
        { key: 'gefahren', parts: [
          { ...part, key: 'ch.gefahren', name: 'Naturgefahren', status: 'fehler', error: 'geodienste.ch nicht erreichbar.' },
          { ...part, key: 'ch.altlasten', name: 'Altlasten', status: 'aus' }] },
      ],
    });
    show('/grundstuecke/a#gwr');
    const gwr = await screen.findByRole('region', { name: 'Gebäuderegister (GWR)' });
    expect(within(gwr).getByText('Holz')).toBeInTheDocument();
    expect(within(gwr).getByText('190 123 457')).toBeInTheDocument();
    const section = (name: string) => within(screen.getByRole('region', { name }));
    expect(await section('Baugesuche und Bewilligungen').findByText(/noch nicht in Dossra/)).toBeInTheDocument();
    expect(section('Ausschreibungen').getByRole('link', { name: 'Neubau Schulhaus ↗' })).toHaveAttribute('href', 'https://www.simap.ch/x');
    expect(section('Ausschreibungen').getByText('Die neusten 1 von 43, Kanton ZG.')).toBeInTheDocument();
    expect(section('Denkmalschutz und Inventare').getByText('Nicht gefunden.')).toBeInTheDocument();
    expect(section('Gefahren, Lärm, Altlasten').getByText(/geodienste.ch nicht erreichbar/)).toBeInTheDocument();
    expect(section('Gefahren, Lärm, Altlasten').getByRole('link', { name: 'Einschalten' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'ISOS ↗' }).getAttribute('href')).toContain('E=2687420&N=1220315');
    expect(screen.getByRole('link', { name: 'ÖREB und Karten im Projekt' })).toHaveAttribute('href', '/projekte/p1/grundstueck');
  });

  it('searches from a parcel page back to the list', async () => {
    show('/grundstuecke/b');
    await screen.findByRole('heading', { name: /Ingenbohl 3155/ });
    await userEvent.type(screen.getByRole('textbox', { name: 'Grundstück suchen' }), 'Seestrasse{Enter}');
    expect(await screen.findByText('2 Grundstücke')).toBeInTheDocument();
    expect(screen.getByTestId('where').textContent).toBe('/grundstuecke?q=Seestrasse');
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
  it('loads all parcels in view once zoomed in, with their details', async () => {
    const inView: MapParcel = {
      id: null, egrid: 'CH7', number: '940', canton: 'SZ', label: 'Schwyz 940', address: 'Herrengasse 20', area_m2: 1628,
      year: 1981, buildings: 1, dwellings: 5, zone: null, project: null, outline: [[[47.1, 8.6], [47.1, 8.61], [47.11, 8.6]]],
    };
    routes['GET /api/grundstuecke/karte'] = () => ({ items: [inView], truncated: false });
    show('/grundstuecke?ansicht=karte');
    await userEvent.click(await screen.findByRole('button', { name: /Näher zoomen/ }));
    await waitFor(() => expect(calls.some((u) => u.pathname === '/api/grundstuecke/karte')).toBe(true));
    const bbox = calls.find((u) => u.pathname === '/api/grundstuecke/karte')!.searchParams.get('bbox')!;
    expect(bbox.split(',')).toHaveLength(4);
    expect(parcelTooltip(inView)).toBe("Schwyz 940 · Herrengasse 20 · 1'628 m² · Baujahr 1981 · 5 Whg.");
  });


  it('offers geo.admin.ch (default) and OpenStreetMap as background', async () => {
    show('/grundstuecke?ansicht=karte');
    const group = await screen.findByRole('group', { name: 'Hintergrundkarte' });
    expect(within(group).getByRole('button', { name: 'geo.admin.ch' })).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(within(group).getByRole('button', { name: 'OpenStreetMap' }));
    await waitFor(() => expect(screen.getByTestId('where').textContent).toContain('karte=osm'));
    expect(within(group).getByRole('button', { name: 'OpenStreetMap' })).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('Importe vom Kanton', () => {
  const empty = { refusal: null, formats: 'PDF', terms: null, terms_url: null, items: [] };

  it('uploads a file and shows what it says about the parcel', async () => {
    routes['GET /api/grundstuecke/b/importe'] = () => empty;
    render(<ImportsCard parcelId="b" />);
    const input = await screen.findByLabelText('Datei importieren');
    // Wait for the first list: its answer must not land after the upload's and overwrite it.
    await screen.findByText(/Noch nichts importiert/);
    routes['POST /api/grundstuecke/b/importe'] = () => ({ ...empty, items: [{
      id: 'i1', name: 'zonen.geojson', size: 10, source: 'Kanton SZ', uploaded_by: 'Lea Muster', created_at: '2026-12-21T10:00:00Z',
      can_delete: true, egrid_found: true, facts: [], features: [{ layer: 'Zonenplan', values: { zone: 'W3' } }],
    }] });
    routes['POST /api/grundstuecke/b/importe'] = routes['GET /api/grundstuecke/b/importe']; // the mock matches by method
    await userEvent.upload(input, new File(['{}'], 'zonen.geojson'));
    expect(await screen.findByRole('link', { name: 'zonen.geojson' })).toHaveAttribute('href', '/api/grundstuecke/b/importe/i1');
    expect(screen.getByText('W3')).toBeInTheDocument();
  });

  it('says why a canton is not ready', async () => {
    routes['GET /api/grundstuecke/a/importe'] = () => ({ ...empty, refusal: 'Noch nicht geprüft.' });
    render(<ImportsCard parcelId="a" />);
    expect(await screen.findByText('Noch nicht geprüft.')).toBeInTheDocument();
    expect(screen.queryByLabelText('Datei importieren')).toBeNull();
  });
});
