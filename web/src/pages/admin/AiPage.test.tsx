import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { mockFetch, renderAt } from '../../test/render';
import type { AiState } from './api';
import AdminRoutes from './routes';

const STATE: AiState = {
  enabled: false, provider: 'infomaniak', product_id: '', models: { infomaniak: 'modell-a', proton: 'lumo-lite' },
  has_key: { infomaniak: false, proton: false }, needs_product: { infomaniak: true, proton: false },
  reads: { files: true, laws: true, vkf: false }, outbound: true,
};

function show(put: (body: Record<string, unknown>) => unknown) {
  const sent: Record<string, unknown>[] = [];
  mockFetch({
    '/api/admin/ai': (_url: URL, init?: RequestInit) => {
      if (init?.method !== 'PUT') return STATE;
      const body = JSON.parse(String(init.body)) as Record<string, unknown>;
      sent.push(body);
      return put(body);
    },
    '/api/admin/ai/test': { ok: true, detail: 'modell-a', models: ['modell-a', 'modell-b'] },
  });
  renderAt(<Routes><Route path="/admin/*" element={<AdminRoutes />} /></Routes>, '/admin/ki');
  return sent;
}
afterEach(() => vi.unstubAllGlobals());

describe('System › KI-Antworten', () => {
  it('saves key and product number, checks them and forgets the key', async () => {
    const sent = show(() => ({ ...STATE, product_id: '4711', has_key: { infomaniak: true, proton: false } }));
    const key = await screen.findByLabelText('API-Schlüssel');
    await userEvent.type(key, 'geheim');
    await userEvent.type(screen.getByLabelText('Produktnummer'), '4711');
    await userEvent.click(screen.getByRole('button', { name: 'Speichern und prüfen' }));
    expect(await screen.findByText(/Verbindung ok/)).toBeInTheDocument();
    expect(sent).toEqual([{ model: 'modell-a', api_key: 'geheim', product_id: '4711' }]);
    expect(key).toHaveValue('');
  });

  it('keeps paid standards locked and switches the rest', async () => {
    const sent = show(() => STATE);
    expect(await screen.findByRole('switch', { name: 'SIA und andere bezahlte Normen' })).toBeDisabled();
    await userEvent.click(screen.getByRole('switch', { name: 'VKF-Vorschriften' }));
    await waitFor(() => expect(sent).toEqual([{ reads: { vkf: true } }]));
  });

  it('shows why it cannot be switched on', async () => {
    show(() => new Response(JSON.stringify({ detail: 'Für Infomaniak fehlt der API-Schlüssel.' }), { status: 422 }));
    await userEvent.click(await screen.findByRole('switch', { name: 'KI-Antworten' }));
    expect(await screen.findByText('Für Infomaniak fehlt der API-Schlüssel.')).toBeInTheDocument();
  });
});
