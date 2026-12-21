/** Grundstück tab against a fake server (fetch is replaced; no network). */
import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider, useAuth } from '../../auth';
import type { ProjectDetail, SiteInfo } from './api';
import ProjectsRoutes from './routes';

const ME = { id: 'u1', email: 'lea@example.ch', name: 'Lea Muster', role: 'member', nas_groups: ['projekte'], office: 'Muster Architektur AG' };
const PROJECT: ProjectDetail = {
  id: 'p1', number: '2205', name: 'MFH Lindenhof', phase: null, status: 'aktiv', municipality: 'Oberägeri', canton: 'ZG', tags: [],
  visibility: 'buero', address: 'Lindenweg 4', egrid: null, description: null, folders: [], hidden_folders: 0, members: [], norms: [],
  alerts: [], my_role: 'mitarbeit', can_edit: false,
};

function site(over: Partial<SiteInfo> = {}): SiteInfo {
  return {
    status: 'fertig', query: 'Lindenweg 4, Oberägeri ZG', error: null, fetched_at: '2026-12-18T10:00:00Z',
    data: {
      location: { label: 'Lindenweg 4 6315 Oberägeri', e: 2687250, n: 1220430 },
      parcel: { number: '1234', egrid: 'CH123456789012', municipality: 'Oberägeri', canton: 'ZG', area: 1240, polygon: [[2687230, 1220415], [2687270, 1220415], [2687270, 1220450], [2687230, 1220415]] },
      zone: { code: 'W3', label: 'Wohnzone 3 (W3)', documents: [{ title: 'Bauordnung der Gemeinde', url: 'https://example.org/bauordnung.pdf' }], source: 'ÖREB-Kataster' },
      oereb: {
        service: 'https://oereb.example-kanton.ch/oereb', created: '2026-12-18', es: 'II',
        themes: [
          { code: 'ch.Nutzungsplanung', name: 'Nutzungsplanung', affected: true, summary: 'Wohnzone 3 (W3)' },
          { code: 'ch.Laermempfindlichkeitsstufen', name: 'Lärmempfindlichkeitsstufe', affected: true, summary: 'Empfindlichkeitsstufe II' },
          { code: 'ch.Gewaesserraum', name: 'Gewässerraum', affected: false },
        ],
      },
      buildings: [{ egid: '190123456', address: 'Lindenweg 4', year: 1962, flats: 6, floors: 4, category: 'Wohngebäude', heating: 'Öl' }],
      height: 742.3, solar: { class: 4, label: 'sehr gut', mwh: 21 }, quake_zone: 'Z1b', noise: { day: 58, night: 49 }, hazard: null,
      map: { bbox: [2687100, 1220355, 2687400, 1220505], credits: { zonen: '© swisstopo, ARE, Kantone' }, layers: ['zonen', 'luftbild'] },
      notes: [],
    },
    search: { zone: 'W3', es: 'II', egrid: 'CH123456789012', parzelle: '1234', erdbebenzone: 'Z1b' },
    oereb_pdf: null,
    baudaten: [{ icon: '₣', title: 'Baupreisindex', detail: 'BFS, halbjährlich', url: 'https://www.bfs.admin.ch' }],
    outbound: true,
    ...over,
  };
}

let siteAnswer: () => SiteInfo;
let calls: string[];

beforeEach(() => {
  calls = [];
  siteAnswer = () => site();
  vi.stubGlobal('fetch', vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://dossra.test');
    const key = `${init?.method ?? 'GET'} ${url.pathname}`;
    calls.push(key);
    const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200 });
    if (key === 'GET /api/auth/me') return json(ME);
    if (key === 'GET /api/projects/p1') return json(PROJECT);
    if (key === 'GET /api/projects/p1/grundstueck') return json(siteAnswer());
    if (key === 'POST /api/projects/p1/grundstueck/oereb-pdf') return json(site({ oereb_pdf: { name: 'OEREB-Auszug_CH123456789012_2026-12-21.pdf', at: '2026-12-21T15:00:00Z' } }));
    if (key === 'POST /api/projects/p1/grundstueck/aktualisieren') return json(site({ status: 'laeuft' }));
    return new Response(JSON.stringify({ detail: 'Nicht gefunden.' }), { status: 404 });
  }));
});
afterEach(() => vi.unstubAllGlobals());

function SignedIn() {
  return useAuth().user ? <ProjectsRoutes /> : null;
}

function show(path = '/projekte/p1/grundstueck') {
  return render(
    <MantineProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/projekte/*" element={<SignedIn />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </MantineProvider>,
  );
}

describe('Grundstück tab', () => {
  it('shows parcel, zone, ÖREB, building and search hints', async () => {
    show();
    expect(await screen.findByText('W3 · Wohnzone 3')).toBeInTheDocument();
    expect(screen.getByText("1'240 m²")).toBeInTheDocument();
    expect(screen.getByText('1234, Oberägeri ZG')).toBeInTheDocument();
    expect(screen.getByText('EGID 190 123 456 · Baujahr 1962 · 6 Wohnungen')).toBeInTheDocument();
    expect(screen.getByText('Tag 58 dB · Nacht 49 dB')).toBeInTheDocument();
    expect(screen.getByText('Z1b (SIA 261)')).toBeInTheDocument();
    expect(screen.getByText('CH 1234 5678 9012')).toBeInTheDocument();
    expect(screen.getByText('Dach: sehr gut, 21 MWh/Jahr')).toBeInTheDocument();
    expect(screen.getByText('betroffen: W3')).toBeInTheDocument();
    expect(screen.getByText('ES II')).toBeInTheDocument();
    expect(screen.getByText('zone:W3')).toBeInTheDocument();
    expect(screen.getByText('es:II')).toBeInTheDocument();
    // Nothing found is said, not guessed.
    expect(screen.getAllByText('nicht gefunden').length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: 'Grundstück' })).toHaveClass('active');
    expect(screen.getByRole('img', { name: /Karte Zonen/ })).toHaveAttribute('src', expect.stringContaining('/grundstueck/karte/zonen'));
  });

  it('switches the map layer', async () => {
    show();
    await userEvent.click(await screen.findByRole('button', { name: 'Luftbild' }));
    expect(screen.getByRole('img', { name: /Karte Luftbild/ })).toHaveAttribute('src', expect.stringContaining('/karte/luftbild'));
  });

  it('keeps the official ÖREB extract in Dossra', async () => {
    show();
    await userEvent.click(await screen.findByRole('button', { name: 'Amtlichen Auszug als PDF ablegen' }));
    const link = await screen.findByRole('link', { name: 'Auszug vom 21.12.2026 öffnen' });
    expect(link).toHaveAttribute('href', '/api/projects/p1/grundstueck/oereb-pdf');
    expect(calls).toContain('POST /api/projects/p1/grundstueck/oereb-pdf');
  });

  it('waits while the server fetches, then shows the data', async () => {
    let n = 0;
    siteAnswer = () => (n++ === 0 ? site({ status: 'laeuft', data: null }) : site());
    show();
    expect(await screen.findByText('Grundstücksdaten werden geholt …')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('W3 · Wohnzone 3')).toBeInTheDocument(), { timeout: 5000 });
  });

  it('explains a project without address', async () => {
    siteAnswer = () => site({ status: 'keine_adresse', data: null, query: null });
    show();
    expect(await screen.findByText('Keine Adresse')).toBeInTheDocument();
  });

  it('says when the address was not found', async () => {
    siteAnswer = () => site({ status: 'fehler', data: null, error: 'Adresse nicht gefunden' });
    show();
    expect(await screen.findByText('Grundstück nicht gefunden')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Nochmals versuchen' }));
    expect(calls).toContain('POST /api/projects/p1/grundstueck/aktualisieren');
  });
});
