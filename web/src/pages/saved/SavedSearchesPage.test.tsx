import { MantineProvider } from '@mantine/core';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SavedSearch } from './api';
import { SavedSearchesPage } from './SavedSearchesPage';

const base = { types: [], group_name: null, project: null, owner: 'Anna Admin', mine: false, can_edit: false, created: '', updated: '' };
const ITEMS: SavedSearch[] = [
  { ...base, id: '1', name: 'Meine Treppen', query: 'Treppe', scope: 'privat', owner: 'Ben', mine: true, can_edit: true },
  { ...base, id: '2', name: 'Brandschutz Büro', query: 'Brandschutz', types: ['pdf'], scope: 'buero' },
  { ...base, id: '3', name: 'Seeblick Pläne', query: 'Grundriss', scope: 'projekt', project: { id: 'p1', number: '2101', name: 'Seeblick' } },
];

let calls: { method: string; url: string }[] = [];

function mockFetch(items: SavedSearch[]) {
  calls = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ method: init?.method ?? 'GET', url });
    if (init?.method === 'DELETE') return new Response(null, { status: 204 });
    return new Response(JSON.stringify(items), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
}

function renderPage() {
  return render(
    <MantineProvider env="test">
      <MemoryRouter>
        <SavedSearchesPage />
      </MemoryRouter>
    </MantineProvider>,
  );
}

describe('SavedSearchesPage', () => {
  beforeEach(() => mockFetch(ITEMS));
  afterEach(() => vi.unstubAllGlobals());

  it('lists saved searches with their scope and a link to the search page', async () => {
    renderPage();
    const row = (await screen.findByText('Brandschutz Büro')).closest('tr')!;
    expect(within(row).getByText('Ganzes Büro')).toBeInTheDocument();
    expect(within(row).getByRole('link', { name: 'Öffnen' })).toHaveAttribute('href', '/?q=Brandschutz&typ=pdf');
    expect(screen.getByText('Projekt 2101')).toBeInTheDocument();
  });

  it('offers change and delete only where allowed', async () => {
    renderPage();
    await screen.findByText('Meine Treppen');
    expect(screen.getByRole('button', { name: 'Meine Treppen löschen' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Brandschutz Büro löschen' })).not.toBeInTheDocument();
  });

  it('filters by scope', async () => {
    renderPage();
    await screen.findByText('Meine Treppen');
    await userEvent.click(screen.getByRole('button', { name: /Nur ich/ }));
    expect(screen.getByText('Meine Treppen')).toBeInTheDocument();
    expect(screen.queryByText('Brandschutz Büro')).not.toBeInTheDocument();
  });

  it('deletes after confirming', async () => {
    vi.stubGlobal('confirm', () => true);
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Meine Treppen löschen' }));
    expect(calls.some((c) => c.method === 'DELETE' && c.url === '/api/saved-searches/1')).toBe(true);
  });

  it('explains what to do when nothing is saved', async () => {
    mockFetch([]);
    renderPage();
    expect(await screen.findByText('Noch nichts gespeichert')).toBeInTheDocument();
  });
});
