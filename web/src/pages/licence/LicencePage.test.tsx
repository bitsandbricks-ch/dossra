import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mockFetch, renderAt } from '../../test/render';
import type { LicenceInfo } from './api';
import { LicencePage } from './LicencePage';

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
    licence_id: 'DXL-20270101-ABCD',
    licensee: { name: 'Muster Architektur AG', reference: 'K-1001', contact: null },
    issued_at: '2027-01-01T00:00:00+00:00',
    not_before: '2027-01-01T00:00:00+00:00',
    expires_at: '2028-01-01T00:00:00+00:00',
    grace_days: 30,
    grace_ends_at: '2028-01-31T00:00:00+00:00',
    evaluation: false,
  },
};

describe('LicencePage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows that indexing is paused without a key', async () => {
    mockFetch({ '/api/licence': MISSING });
    renderAt(<LicencePage />);
    expect(await screen.findByText('Kein Lizenzschlüssel')).toBeInTheDocument();
    expect(screen.getByText(/Indexierung pausiert, die Suche läuft weiter/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Installieren' })).toBeDisabled();
  });

  it('installs a pasted key and shows the licence', async () => {
    const calls = mockFetch({ '/api/licence': MISSING, '/api/admin/licence': VALID });
    renderAt(<LicencePage />);
    await userEvent.type(await screen.findByLabelText('Lizenzschlüssel'), 'KEY');
    await userEvent.click(screen.getByRole('button', { name: 'Installieren' }));
    expect(await screen.findByText('Lizenzschlüssel installiert.')).toBeInTheDocument();
    expect(screen.getByText('Muster Architektur AG (K-1001)')).toBeInTheDocument();
    expect(screen.getByText('3 von 15')).toBeInTheDocument();
    const put = calls.find((c) => c.init?.method === 'PUT');
    expect(put?.url.pathname).toBe('/api/admin/licence');
    expect(JSON.parse(String(put?.init?.body))).toEqual({ text: 'KEY' });
  });

  it('shows the server message when a key is refused', async () => {
    mockFetch({
      '/api/licence': MISSING,
      '/api/admin/licence': () => new Response(JSON.stringify({ detail: 'Die Signatur des Lizenzschlüssels ist ungültig.' }), { status: 422 }),
    });
    renderAt(<LicencePage />);
    await userEvent.type(await screen.findByLabelText('Lizenzschlüssel'), 'KEY');
    await userEvent.click(screen.getByRole('button', { name: 'Installieren' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Signatur des Lizenzschlüssels ist ungültig');
  });
});
