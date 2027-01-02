import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SaveSearchDialog } from './SaveSearchDialog';

const OPTIONS = { buero: false, groups: ['projekte'], projects: [] };

describe('SaveSearchDialog', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('saves the current search privately by default', async () => {
    const posted: unknown[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posted.push(JSON.parse(String(init.body)));
        return new Response(JSON.stringify({ id: 'x' }), { status: 201, headers: { 'Content-Type': 'application/json' } });
      }
      return new Response(JSON.stringify(OPTIONS), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }));
    const onSaved = vi.fn();
    render(
      <MantineProvider env="test">
        <SaveSearchDialog opened onClose={() => {}} onSaved={onSaved}
          search={{ query: 'Brandschutz', types: ['pdf'], project_id: null }} />
      </MantineProvider>,
    );
    const name = await screen.findByLabelText(/Name/);
    expect(name).toHaveValue('Brandschutz');
    await userEvent.clear(name);
    await userEvent.type(name, 'Brandschutz PDFs');
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(posted[0]).toEqual({ name: 'Brandschutz PDFs', query: 'Brandschutz', scope: 'privat', group_name: null,
      project_id: null, types: ['pdf'] });
  });
});
