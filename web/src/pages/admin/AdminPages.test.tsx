import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Provider, Source } from './api';
import AdminRoutes from './routes';
import { SMB_SCHEMA } from './fixtures';

const SMB: Provider = {
  id: 'smb.share', name: 'NAS-Freigabe (SMB)', description: 'Liest eine SMB-Freigabe.', version: '1.0.0',
  capabilities: ['files.source/1'], source_permissions: false, settings_schema: SMB_SCHEMA,
  secrets: [{ key: 'password', label: 'Passwort des NAS-Kontos', required: true, help: null }],
};

const SOURCE: Source = {
  id: 's1', name: 'NAS Projekte', provider_id: 'smb.share', provider: 'NAS-Freigabe (SMB)',
  settings: { server: 'nas', share: 'Projekte', base_path: '', username: 'dossra', port: 445, encrypt: false, open_url: null, exclude: [] },
  secrets: [{ key: 'password', label: 'Passwort des NAS-Kontos', set: true }], default_groups: ['projekte'],
  ocr_enabled: true, enabled: true, last_sync: null, status: null, files: 12, indexed: 10, errors: 0,
};

type Call = { method: string; url: string; body: unknown };
let calls: Call[] = [];

/** A fake server: answers by method + path; records every call. */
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
    <MantineProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin/*" element={<AdminRoutes />} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('new source', () => {
  it('fills the form from a pasted address and tests it before saving', async () => {
    mockServer({
      'GET /api/admin/providers': [SMB],
      'GET /api/admin/groups': ['projekte'],
      'POST /api/admin/sources/check': { ok: true, detail: 'Freigabe lesbar' },
    });
    const user = userEvent.setup();
    show('/admin/quellen/neu');
    await user.click(await screen.findByRole('button', { name: /NAS-Freigabe \(SMB\)/ }));
    await user.type(screen.getByLabelText('Adresse einfügen'), 'smb://dossra@nas.buero.local/Projekte/2024');
    expect(screen.getByLabelText(/^Server/)).toHaveValue('nas.buero.local');
    expect(screen.getByLabelText(/^Freigabe/)).toHaveValue('Projekte');
    expect(screen.getByLabelText(/^Unterordner/)).toHaveValue('2024');
    expect(screen.getByLabelText(/^Benutzername/)).toHaveValue('dossra');
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Projekte');
    await user.type(screen.getByLabelText(/^Passwort des NAS-Kontos/), 'geheim');
    await user.click(screen.getByRole('button', { name: 'Verbindung testen' }));
    expect(await screen.findByText(/Verbindung ok: Freigabe lesbar/)).toBeInTheDocument();
    const check = calls.find((c) => c.url === '/api/admin/sources/check')!;
    expect(check.body).toMatchObject({
      provider_id: 'smb.share', secrets: { password: 'geheim' },
      settings: { server: 'nas.buero.local', share: 'Projekte', base_path: '2024', username: 'dossra', open_url: 'smb://nas.buero.local/Projekte/2024' },
    });
  });
});

describe('source detail', () => {
  it('never shows the stored password and keeps it when left empty', async () => {
    mockServer({
      'GET /api/admin/sources': [SOURCE],
      'GET /api/admin/providers': [SMB],
      'GET /api/admin/groups': ['projekte'],
      'GET /api/admin/rules': [{ id: 'r1', source_id: 's1', path: '_Office/Personal', groups: [], note: 'nur GL' }],
      'GET /api/admin/sources/s1/folders': [{ path: 'Projekte', name: 'Projekte', files: 10 }],
      'PATCH /api/admin/sources/s1': SOURCE,
    });
    const user = userEvent.setup();
    show('/admin/quellen/s1');
    expect(await screen.findByText('_Office/Personal')).toBeInTheDocument();
    expect(screen.getByText('niemand')).toBeInTheDocument();
    const pw = screen.getByLabelText(/^Passwort des NAS-Kontos/);
    expect(pw).toHaveValue('');
    expect(screen.getByText(/Gespeichert \(verschlüsselt\)/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Änderungen speichern' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    const saved = calls.find((c) => c.method === 'PATCH')!.body as Record<string, unknown>;
    expect(saved.secrets).toEqual({});
    expect(saved).not.toHaveProperty('provider_id');
  });
});
