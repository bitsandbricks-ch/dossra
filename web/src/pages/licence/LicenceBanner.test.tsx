import { screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mockFetch, renderAt } from '../../test/render';
import { LicenceBanner } from './LicenceBanner';

vi.mock('../../auth', () => ({
  useMe: () => ({ role: 'admin', email: 'anna@example.ch', name: 'Anna Admin' }),
  isAdmin: (u: { role: string }) => u.role === 'admin',
}));

describe('LicenceBanner', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('warns and links admins to the licence page', async () => {
    mockFetch({ '/api/licence': { state: 'missing', indexing: false, days_left: null, lab: false, warnings: ['Kein Lizenzschlüssel installiert.'] } });
    renderAt(<LicenceBanner />);
    expect(await screen.findByText('Kein Lizenzschlüssel installiert.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Lizenz verwalten' })).toHaveAttribute('href', '/admin/lizenz');
  });

  it('shows nothing when all is well', async () => {
    const calls = mockFetch({ '/api/licence': { state: 'valid', indexing: true, days_left: 200, lab: false, warnings: [] } });
    const { container } = renderAt(<LicenceBanner />);
    await waitFor(() => expect(calls.length).toBe(1));
    expect(container.querySelector('.licence-banner')).toBeNull();
  });
});
