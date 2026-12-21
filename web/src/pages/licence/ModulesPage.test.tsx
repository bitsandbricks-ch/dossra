import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mockFetch, renderAt } from '../../test/render';
import type { LicenceInfo, ModuleInfo, ModulesInfo } from './api';
import { ModulesPage, shortLicenceId } from './ModulesPage';

const MISSING: LicenceInfo = {
  state: 'missing',
  indexing: false,
  days_left: null,
  lab: false,
  warnings: ['Kein Lizenzschlüssel installiert. Die Indexierung ist pausiert.'],
  limits: { users: null, sources: null },
  usage: { users: 3, sources: 1 },
  dev_key: false,
  licence: null,
};

const VALID: LicenceInfo = {
  ...MISSING,
  state: 'valid',
  indexing: true,
  days_left: 300,
  warnings: [],
  limits: { users: 15, sources: null },
  licence: {
    licence_id: 'DXL-20270101-7K2FQ9',
    licensee: { name: 'Muster Architektur AG', reference: 'K-1001', contact: null },
    issued_at: '2027-01-01T00:00:00+00:00',
    not_before: '2027-01-01T00:00:00+00:00',
    expires_at: '2027-12-31T12:00:00+00:00',
    grace_days: 30,
    grace_ends_at: '2028-01-30T12:00:00+00:00',
    evaluation: false,
  },
};

function mod(id: string, state: ModuleInfo['state'], label: string, extra: Partial<ModuleInfo> = {}): ModuleInfo {
  return { id, name: `Modul ${id}`, tagline: 'Tagline', includes: ['Pläne und 3D'], state, label,
    writable: state !== 'not_licensed' && state !== 'expired', readable: true, until: null, days_left: null,
    add_ons: [], ...extra };
}

const MODULES: ModulesInfo = {
  basis: { id: 'basis', name: 'Dossra Basis', tagline: 'Immer dabei', includes: ['Dateisuche', 'Projekte'] },
  modules: [
    mod('Architektur', 'active', 'Aktiv', { until: '2027-12-31', add_ons: [
      { id: 'kantone', label: 'Kantone SZ, ZG', note: 'inbegriffen', licensed: true, until: '2027-12-31', scope: ['SZ', 'ZG'] },
      { id: 'grundstuecke_plus', label: 'Grundstücke Plus', note: 'Zusatz', licensed: false, until: null, scope: [] },
    ] }),
    mod('Ingenieur', 'trial', 'Test, noch 21 Tage', { days_left: 21 }),
    mod('Tech', 'not_licensed', 'Nicht lizenziert'),
    mod('Privat', 'expired', 'Abgelaufen, nur lesen'),
  ],
};

describe('ModulesPage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows Basis, each module with its state, and the matching button', async () => {
    mockFetch({ '/api/licence': VALID, '/api/modules': MODULES });
    renderAt(<ModulesPage />);
    const basis = await screen.findByRole('region', { name: 'Dossra Basis' });
    expect(within(basis).getByText('Aktiv')).toBeInTheDocument();
    expect(within(basis).getByText('Immer dabei: Dateisuche, Projekte')).toBeInTheDocument();
    expect(within(basis).getByText('DXL-20270101-…-Q9')).toBeInTheDocument();
    expect(basis).toHaveTextContent('gültig bis 31.12.2027 · 15 Personen');

    const arch = screen.getByRole('region', { name: 'Modul Architektur' });
    expect(within(arch).getByText('Aktiv')).toBeInTheDocument();
    expect(within(arch).getByRole('button', { name: 'Einstellungen' })).toBeInTheDocument();
    expect(within(arch).getByText('lizenziert:')).toBeInTheDocument();
    expect(within(arch).getByText('Kantone SZ, ZG')).toBeInTheDocument();
    expect(within(arch).getByText('nicht lizenziert:')).toBeInTheDocument();

    const ing = screen.getByRole('region', { name: 'Modul Ingenieur' });
    expect(within(ing).getByText('Test, noch 21 Tage')).toBeInTheDocument();
    expect(within(ing).getByRole('button', { name: 'Lizenz eingeben' })).toBeInTheDocument();
    const tech = screen.getByRole('region', { name: 'Modul Tech' });
    expect(within(tech).getByRole('button', { name: '30 Tage testen' })).toBeInTheDocument();
    const privat = screen.getByRole('region', { name: 'Modul Privat' });
    expect(within(privat).getByText('Abgelaufen, nur lesen')).toBeInTheDocument();
    expect(screen.getByText(/Daten bleiben, Seiten werden nur noch gelesen/)).toBeInTheDocument();
  });

  it('shows that indexing is paused without a key', async () => {
    mockFetch({ '/api/licence': MISSING, '/api/modules': MODULES });
    renderAt(<ModulesPage />);
    const basis = await screen.findByRole('region', { name: 'Dossra Basis' });
    expect(within(basis).getAllByText('Kein Lizenzschlüssel').length).toBeGreaterThan(0);
    expect(screen.getByText(/Indexierung pausiert, die Suche läuft weiter/)).toBeInTheDocument();
  });

  it('installs a pasted key from the module card and reloads the modules', async () => {
    const calls = mockFetch({ '/api/licence': MISSING, '/api/modules': MODULES, '/api/admin/licence': VALID });
    renderAt(<ModulesPage />);
    const ing = await screen.findByRole('region', { name: 'Modul Ingenieur' });
    await userEvent.click(within(ing).getByRole('button', { name: 'Lizenz eingeben' }));
    expect(await screen.findByRole('button', { name: 'Installieren' })).toBeDisabled();
    await userEvent.type(screen.getByLabelText('Lizenzschlüssel'), 'KEY');
    await userEvent.click(screen.getByRole('button', { name: 'Installieren' }));
    expect(await screen.findByText('Muster Architektur AG (K-1001)')).toBeInTheDocument();
    expect(screen.getByText('3 von 15')).toBeInTheDocument();
    const put = calls.find((c) => c.init?.method === 'PUT');
    expect(put?.url.pathname).toBe('/api/admin/licence');
    expect(JSON.parse(String(put?.init?.body))).toEqual({ text: 'KEY' });
    expect(calls.filter((c) => c.url.pathname === '/api/modules').length).toBe(2);
  });

  it('shows the server message when a key is refused', async () => {
    mockFetch({
      '/api/licence': MISSING,
      '/api/modules': MODULES,
      '/api/admin/licence': () => new Response(JSON.stringify({ detail: 'Die Signatur des Lizenzschlüssels ist ungültig.' }), { status: 422 }),
    });
    renderAt(<ModulesPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Schlüssel eintragen' }));
    await userEvent.type(await screen.findByLabelText('Lizenzschlüssel'), 'KEY');
    await userEvent.click(screen.getByRole('button', { name: 'Installieren' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Signatur des Lizenzschlüssels ist ungültig');
  });

  it('explains how to get a trial key', async () => {
    mockFetch({ '/api/licence': VALID, '/api/modules': MODULES });
    renderAt(<ModulesPage />);
    const tech = await screen.findByRole('region', { name: 'Modul Tech' });
    await userEvent.click(within(tech).getByRole('button', { name: '30 Tage testen' }));
    expect(await screen.findByText(/Testschlüssel von BitsAndBricks/)).toBeInTheDocument();
    expect(await screen.findByRole('dialog')).toHaveTextContent('Lizenznummer an: DXL-20270101-7K2FQ9');
  });
});

describe('shortLicenceId', () => {
  it('keeps short numbers and shortens long ones like the mock', () => {
    expect(shortLicenceId('DXL-TEST-1')).toBe('DXL-TEST-1');
    expect(shortLicenceId('DXL-20270101-7K2FQ9')).toBe('DXL-20270101-…-Q9');
  });
});
