import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mockFetch, renderAt } from '../../test/render';
import type { ModuleSettings } from './api';
import { ModuleSettingsPage } from './ModuleSettingsPage';

const canton = (code: string, name: string, licensed: boolean, on = true) => ({ code, name, key: code.toLowerCase(), licensed, on });

const SETTINGS: ModuleSettings = {
  module: {
    id: 'architektur', name: 'Modul Architektur', tagline: 'Für Architekturbüros', includes: ['Pläne und 3D'],
    state: 'active', label: 'Aktiv', writable: true, readable: true, until: '2027-12-31', days_left: null,
    add_ons: [{ id: 'normen', label: 'Normenregister-Abo', note: '', licensed: false, until: null, scope: [] }],
  },
  switches: [
    { store: 'content', key: 'plans', label: 'Pläne und 3D', help: 'IFC und DXF', on: true },
    { store: 'areas', key: 'parcels', label: 'Grundstücke', help: 'Suche', on: true },
  ],
  cantons: [canton('SZ', 'Schwyz', true), canton('ZG', 'Zug', true, false), canton('ZH', 'Zürich', false)],
  data: {
    key: 'ch', enabled: true,
    parts: [{
      key: 'ch.gwr', name: 'Gebäuderegister (GWR)', description: 'Baujahr', source: 'BFS',
      access: { key: 'download', label: 'Download, offen', icon: '↓' }, terms: '', terms_url: '', mode: 'link',
      own_search: true, switched_on: true, enabled: true, status: '', last_ok: null, last_run: null, items: 0, can_fetch: false,
    }],
  },
};

const show = (settings: ModuleSettings, more: Parameters<typeof mockFetch>[0] = {}) => {
  const calls = mockFetch({ '/api/admin/modules/architektur': settings, ...more });
  renderAt(<Routes><Route path="/admin/lizenz/:id" element={<ModuleSettingsPage />} /></Routes>, '/admin/lizenz/architektur');
  return { puts: () => calls.filter((c) => c.init?.method === 'PUT').map((c) => [c.url.pathname, JSON.parse(String(c.init?.body))]) };
};

describe('ModuleSettingsPage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('switches a licensed canton off and lists the others as not licensed', async () => {
    const { puts } = show(SETTINGS, { '/api/admin/daten/sz': { key: 'sz', enabled: false } });
    const card = await screen.findByRole('region', { name: 'Kantone' });
    expect(within(card).getByText('1 von 2 ein')).toBeInTheDocument();
    expect(within(card).queryByRole('switch', { name: /Zürich/ })).not.toBeInTheDocument();
    expect(card).toHaveTextContent('Nicht lizenziertZürich');
    await userEvent.click(within(card).getByRole('switch', { name: 'Schwyz' }));
    expect(await screen.findByText('Gespeichert.')).toBeInTheDocument();
    expect(puts()).toEqual([['/api/admin/daten/sz', { enabled: false }]]);
  });

  it('"Alle ein" sends only the licensed cantons that are off', async () => {
    const { puts } = show(SETTINGS, { '/api/admin/daten/zg': { key: 'zg', enabled: true } });
    await userEvent.click(await screen.findByRole('button', { name: 'Alle ein' }));
    expect(await screen.findByText('Gespeichert.')).toBeInTheDocument();
    expect(puts()).toEqual([['/api/admin/daten/zg', { enabled: true }]]);
  });

  it('asks before switching content off', async () => {
    const { puts } = show(SETTINGS, { '/api/admin/features': { reread: ['ifc'] } });
    await userEvent.click(await screen.findByRole('switch', { name: 'Pläne und 3D' }));
    expect(puts()).toEqual([]);
    await userEvent.click(await screen.findByRole('button', { name: 'Ausschalten' }));
    expect(await screen.findByText(/liest die betroffenen Dateien neu/)).toBeInTheDocument();
    expect(puts()).toEqual([['/api/admin/features', { content: { plans: false } }]]);
  });

  it('shows the server message when a switch is refused', async () => {
    show(SETTINGS, { '/api/admin/daten/zg': () => new Response(JSON.stringify({ detail: 'Der Kanton Zug ist nicht lizenziert.' }), { status: 402 }) });
    await userEvent.click(await screen.findByRole('switch', { name: 'Zug' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Der Kanton Zug ist nicht lizenziert.');
  });

  it('locks every switch of an expired module', async () => {
    show({ ...SETTINGS, module: { ...SETTINGS.module, state: 'expired', label: 'Abgelaufen, nur lesen', writable: false } });
    expect(await screen.findByText(/Das Modul ist abgelaufen/)).toBeInTheDocument();
    for (const x of screen.getAllByRole('switch')) expect(x).toBeDisabled();
  });
});
