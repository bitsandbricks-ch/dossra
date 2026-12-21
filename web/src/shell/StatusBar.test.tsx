import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mockFetch, renderAt } from '../test/render';
import { StatusBar, useOverview } from './StatusBar';

function Bar() {
  return <StatusBar {...useOverview()} />;
}

vi.mock('../auth', () => ({
  useMe: () => ({ role: 'admin', email: 'anna@example.ch', name: 'Anna Admin' }),
  isAdmin: (u: { role: string }) => u.role === 'admin',
}));

const OVERVIEW = { files: 10, indexed: 10, pending: 0, errors: 0, sources: 1, source_problems: 0, last_sync: null, alerts: [] };

describe('StatusBar', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('says when indexing is paused for lack of a licence key', async () => {
    mockFetch({ '/api/overview': OVERVIEW, '/api/licence': { state: 'missing', indexing: false, days_left: null, lab: false, warnings: [] } });
    renderAt(<Bar />);
    const link = await screen.findByRole('link', { name: 'Indexierung pausiert: keine gültige Lizenz' });
    expect(link).toHaveAttribute('href', '/admin/lizenz');
  });

  it('says nothing about the licence while indexing runs', async () => {
    mockFetch({ '/api/overview': OVERVIEW, '/api/licence': { state: 'valid', indexing: true, days_left: 200, lab: false, warnings: [] } });
    renderAt(<Bar />);
    expect(await screen.findByText('Index 10 Dateien')).toBeInTheDocument();
    expect(screen.queryByText(/Indexierung pausiert/)).toBeNull();
  });
});
