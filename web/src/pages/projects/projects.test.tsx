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
    id: 'p1', number: '2401', name: 'Wohnhaus Seeblick', phase: 'Projektierung', status: 'aktiv', municipality: 'Musterdorf',
    canton: 'SZ', tags: ['Holzbau'], visibility: 'buero', address: 'Seestrasse 1', egrid: null, description: null,
    folders: [{ id: 'f1', source_id: 's1', source: 'NAS', path: 'Projekte/2401_Seeblick', files: 1250 }],
    hidden_folders: 0, members: [{ user_id: 'u1', name: 'Lea Muster', email: 'lea@example.ch', role: 'leitung' }],
    norms: [], alerts: [], my_role: 'leitung', can_edit: true, ...over,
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
