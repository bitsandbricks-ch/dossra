/** Projekte pages against a fake server (fetch is replaced; no network). */
import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider, useAuth } from '../../auth';
import ProjectsRoutes from './routes';
import type { ProjectDetail } from './api';

type Handler = (url: URL, init?: RequestInit) => unknown;
let routes: Record<string, Handler>;
let calls: { method: string; url: URL; body: unknown }[];

const ME_LEAD = { id: 'u1', email: 'lea@example.ch', name: 'Lea Muster', role: 'member', nas_groups: ['projekte'], office: 'Muster Architekten' };
const ME_ADMIN = { ...ME_LEAD, id: 'u0', role: 'admin', name: 'Ada Admin' };

function project(over: Partial<ProjectDetail> = {}): ProjectDetail {
  return {
    id: 'p1', number: '2401', name: 'Wohnhaus Seeblick', type: 'architektur', type_label: 'Architektur', phase: 'Projektierung', status: 'aktiv', municipality: 'Musterdorf',
    canton: 'SZ', tags: ['Holzbau'], visibility: 'buero', address: 'Seestrasse 1', egrid: null, description: null,
    folders: [{ id: 'f1', source_id: 's1', source: 'NAS', path: 'Projekte/2401_Seeblick', files: 1250 }],
    hidden_folders: 0, members: [{ user_id: 'u1', name: 'Lea Muster', email: 'lea@example.ch', role: 'leitung' }],
    norms: [], alerts: [], my_role: 'leitung', can_edit: true,
    type_info: { id: 'architektur', label: 'Architektur', parts: ['grundstueck'], writable: true }, ...over,
  };
}

beforeEach(() => {
  calls = [];
  routes = { 'GET /api/auth/me': () => ME_LEAD };
  vi.stubGlobal('fetch', vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://dossra.test');
    const method = init?.method ?? 'GET';
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const handler = routes[`${method} ${url.pathname}`];
    if (!handler) return new Response(JSON.stringify({ detail: 'Nicht gefunden.' }), { status: 404 });
    const data = handler(url, init);
    return data === undefined ? new Response(null, { status: 204 }) : new Response(JSON.stringify(data), { status: 200 });
  }));
});
afterEach(() => vi.unstubAllGlobals());

/** Like App.tsx: pages render only once /api/auth/me has answered. */
function SignedIn() {
  return useAuth().user ? <ProjectsRoutes /> : null;
}

function show(path: string) {
  return render(
    <MantineProvider env="test">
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

describe('Projektliste', () => {
  it('lists projects and offers "Neues Projekt" only to admins', async () => {
    routes['GET /api/projects'] = () => [project()];
    show('/projekte');
    expect(await screen.findByText('Wohnhaus Seeblick')).toBeInTheDocument();
    expect(screen.getByText('2401')).toBeInTheDocument();
    expect(screen.queryByText('Neues Projekt')).not.toBeInTheDocument();
    expect(calls.find((c) => c.url.pathname === '/api/projects')?.url.searchParams.get('status')).toBe('aktiv');
  });

  it('shows the create link for admins', async () => {
    routes['GET /api/auth/me'] = () => ME_ADMIN;
    routes['GET /api/projects'] = () => [];
    show('/projekte');
    expect(await screen.findByText('Neues Projekt')).toBeInTheDocument();
    expect(await screen.findByText('Hier gibt es noch keine Projekte.')).toBeInTheDocument();
  });
});

describe('Projekt', () => {
  it('never shows the path of a folder the NAS hides', async () => {
    routes['GET /api/projects/p1'] = () =>
      project({ folders: [], hidden_folders: 2, my_role: 'mitarbeit', can_edit: false });
    show('/projekte/p1');
    expect(await screen.findByText(/2 weitere Ordner sind/)).toBeInTheDocument();
    expect(screen.queryByText('Ordner verknüpfen')).not.toBeInTheDocument();
    expect(screen.queryByText('Bearbeiten')).not.toBeInTheDocument();
    expect(screen.queryByText('Projekte/2401_Seeblick')).not.toBeInTheDocument();
  });

  it('a hidden or missing project is "not found"', async () => {
    show('/projekte/geheim');
    expect(await screen.findByText(/Diese Seite gibt es nicht/)).toBeInTheDocument();
  });

  it('searches only inside the project', async () => {
    routes['GET /api/projects/p1'] = () => project();
    routes['GET /api/projects/p1/people'] = () => [];
    routes['GET /api/norms'] = () => [];
    routes['GET /api/search'] = (url) => ({
      query: url.searchParams.get('q'), documents: 1, pages: 1, took_ms: 4, error: null, norms: [], scope: null, offset: 0, limit: 20,
      hits: [{ id: 'd1', name: 'brandschutz.pdf', title: null, ext: 'pdf', path: 'Projekte/2401_Seeblick/brandschutz.pdf', folder: '',
        source: 'NAS', open_url: null, snippet: 'Das <b>Treppenhaus</b> ist EI 60', page: '7', pages: [], modified: '2026-12-01T10:00:00Z',
        size: 1000, ocr: false, project: null }],
    });
    show('/projekte/p1');
    await userEvent.type(await screen.findByLabelText('Im Projekt suchen'), 'Treppenhaus');
    expect(await screen.findByText('brandschutz.pdf')).toBeInTheDocument();
    expect(screen.getByText('S. 7')).toBeInTheDocument();
    const call = calls.find((c) => c.url.pathname === '/api/search');
    expect(call?.url.searchParams.get('projekt')).toBe('p1');
  });

  it('links a folder through the picker', async () => {
    routes['GET /api/projects/p1'] = () => project({ folders: [] });
    routes['GET /api/projects/p1/people'] = () => [];
    routes['GET /api/norms'] = () => [];
    routes['GET /api/projects/p1/folder-options'] = (url) => {
      const path = url.searchParams.get('path') ?? '';
      const sources = [{ id: 's1', name: 'NAS Büro' }];
      if (!url.searchParams.get('source_id')) return { sources, path: '', folders: [], files: 0 };
      if (!path) return { sources, path, folders: [{ name: 'Projekte', path: 'Projekte', files: 3 }], files: 3 };
      return { sources, path, folders: [], files: 3 };
    };
    routes['POST /api/projects/p1/folders'] = () => ({ id: 'f9', path: 'Projekte' });
    show('/projekte/p1');
    await userEvent.click(await screen.findByText('Ordner verknüpfen'));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(await within(dialog).findByText('NAS Büro'));
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Projekte' }));
    await waitFor(() => expect(within(dialog).getByText('3 Dateien, die du siehst')).toBeInTheDocument());
    await userEvent.click(within(dialog).getByText('Diesen Ordner verknüpfen'));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ source_id: 's1', path_prefix: 'Projekte' });
  });
});

/** Board "Idee 22": Architektur active, Tech in trial, Ingenieur ended, Treuhand never licensed. */
const TYPES = {
  default: 'architektur',
  types: [
    { id: 'allgemein', label: 'Allgemein', hint: 'Ohne Modul', module: null, parts: [], state: 'active', state_label: null, selectable: true, licensed: true },
    { id: 'architektur', label: 'Architektur', hint: 'Bauprojekt', module: 'architektur', parts: ['grundstueck'], state: 'active', state_label: 'Aktiv', selectable: true, licensed: true },
    { id: 'ingenieur', label: 'Ingenieur', hint: 'Statik', module: 'ingenieur', parts: ['grundstueck'], state: 'expired', state_label: 'Abgelaufen, nur lesen', selectable: false, licensed: true },
    { id: 'tech', label: 'Tech', hint: 'IT-Projekt', module: 'tech', parts: [], state: 'trial', state_label: 'Test, noch 23 Tage', selectable: true, licensed: true },
    { id: 'treuhand', label: 'Treuhand', hint: 'Mandat', module: 'treuhand', parts: [], state: 'not_licensed', state_label: 'Nicht lizenziert', selectable: false, licensed: false },
  ],
};

describe('Projekttyp (Idee 22)', () => {
  it('offers only licensed types, starts with the preset type and hides parcel fields for Tech', async () => {
    routes['GET /api/auth/me'] = () => ME_ADMIN;
    routes['GET /api/projects/types'] = () => TYPES;
    routes['POST /api/projects'] = () => ({ ...project(), id: 'p2' });
    show('/projekte/neu');
    const arch = await screen.findByRole('radio', { name: /Architektur/ });
    expect(arch).toBeChecked();
    expect(screen.getByRole('radio', { name: /Tech · Test, noch 23 Tage/ })).toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: /Ingenieur/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: /Treuhand/ })).not.toBeInTheDocument();
    expect(screen.getByLabelText('E-GRID')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('radio', { name: /Tech/ }));
    expect(screen.queryByLabelText('E-GRID')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Adresse')).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Nummer/), 'T-014');
    await userEvent.type(screen.getByLabelText(/^Name/), 'Netzwerk Umbau');
    await userEvent.click(screen.getByText('Speichern'));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect((calls.find((c) => c.method === 'POST')?.body as { type: string }).type).toBe('tech');
  });

  it('shows no picker when only one type can be chosen', async () => {
    routes['GET /api/auth/me'] = () => ME_ADMIN;
    routes['GET /api/projects/types'] = () => ({ default: 'allgemein', types: [TYPES.types[0], TYPES.types[4]] });
    show('/projekte/neu');
    expect(await screen.findByText('Projekt anlegen')).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.url.pathname === '/api/projects/types')).toBe(true));
    expect(screen.queryByText('Projekttyp')).not.toBeInTheDocument();
  });

  it('keeps an ended type on its project, read-only, with a note', async () => {
    routes['GET /api/projects/p1'] = () =>
      project({ type: 'ingenieur', type_label: 'Ingenieur', type_info: { id: 'ingenieur', label: 'Ingenieur', parts: ['grundstueck'], writable: false } });
    routes['GET /api/projects/p1/people'] = () => [];
    routes['GET /api/norms'] = () => [];
    show('/projekte/p1');
    expect(await screen.findByText(/Modul Ingenieur abgelaufen/)).toBeInTheDocument();
    expect(screen.getByText('E-GRID')).toBeInTheDocument();
  });

  it('a Tech project shows no E-GRID', async () => {
    routes['GET /api/projects/p1'] = () =>
      project({ type: 'tech', type_label: 'Tech', type_info: { id: 'tech', label: 'Tech', parts: [], writable: true } });
    routes['GET /api/projects/p1/people'] = () => [];
    routes['GET /api/norms'] = () => [];
    show('/projekte/p1');
    expect(await screen.findByText('Tech')).toBeInTheDocument();
    expect(screen.queryByText('E-GRID')).not.toBeInTheDocument();
  });

  it('filters the list by type only when several types are in use', async () => {
    routes['GET /api/projects'] = () => [project(), project({ id: 'p2', number: 'T-014', name: 'Netzwerk Umbau', type: 'tech', type_label: 'Tech' })];
    show('/projekte');
    await userEvent.click(await screen.findByRole('button', { name: 'Tech' }));
    expect(screen.queryByText('Wohnhaus Seeblick')).not.toBeInTheDocument();
    expect(screen.getByText('Netzwerk Umbau')).toBeInTheDocument();
  });
});
