import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { normLabel, splitList } from './api';
import { NormDetailPage } from './NormDetailPage';
import { NormListPage } from './NormListPage';
import { fakeServer, renderAt, SAMPLE_NORM, type Call } from './testing';

afterEach(() => vi.unstubAllGlobals());

describe('helpers', () => {
  it('writes number and edition the Swiss way', () => {
    expect(normLabel({ code: 'SIA 181', edition: '2020' })).toBe('SIA 181:2020');
    expect(normLabel({ code: 'VKF-BSR 16-15', edition: null })).toBe('VKF-BSR 16-15');
  });

  it('splits lists on semicolons and commas', () => {
    expect(splitList('Holz; Brandschutz, Fassade ;')).toEqual(['Holz', 'Brandschutz', 'Fassade']);
  });
});

describe('NormListPage', () => {
  it('lists the register and filters by status through the server', async () => {
    const calls = fakeServer({ 'GET /api/norms': [SAMPLE_NORM] });
    renderAt('/normen', '/normen', <NormListPage />);
    expect(await screen.findByText('SIA 358:2010')).toBeInTheDocument();
    expect(screen.getByText('Geländer und Brüstungen')).toBeInTheDocument();
    expect(screen.getByText(/Register, kein Normtext/)).toBeInTheDocument();
    expect(screen.getByText('Ausgabe ungeprüft: noch nicht mit dem Katalog des Herausgebers verglichen.')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'ersetzt' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('status=ersetzt'))).toBe(true));
  });

  it('says "not found" when nothing matches', async () => {
    fakeServer({ 'GET /api/norms': [] });
    renderAt('/normen?q=xyz', '/normen', <NormListPage />);
    expect(await screen.findByText('Kein Eintrag im Register passt zu diesem Filter.')).toBeInTheDocument();
  });

  it('shows register and import buttons to admins only', async () => {
    fakeServer({ 'GET /api/norms': [SAMPLE_NORM] }, 'member');
    renderAt('/normen', '/normen', <NormListPage />);
    await screen.findByText('SIA 358:2010');
    expect(screen.queryByRole('button', { name: 'Norm erfassen' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'CSV importieren' })).not.toBeInTheDocument();
  });

  it('registers a new norm with its sections', async () => {
    const calls = fakeServer({ 'GET /api/norms': [], 'POST /api/norms': (c: Call) => ({ ...SAMPLE_NORM, ...(c.body as object), id: 'n9' }) });
    renderAt('/normen', '/normen', <NormListPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Norm erfassen' }));
    const form = within(await screen.findByRole('dialog'));
    fireEvent.change(form.getByRole('textbox', { name: /^Nummer/ }), { target: { value: 'SIA 500' } });
    fireEvent.change(form.getByRole('textbox', { name: /^Ausgabe/ }), { target: { value: '2009' } });
    fireEvent.change(form.getByRole('textbox', { name: /^Titel/ }), { target: { value: 'Hindernisfreie Bauten' } });
    fireEvent.change(form.getByRole('textbox', { name: /^Themen/ }), { target: { value: 'Hindernisfrei; Rampen' } });
    fireEvent.click(form.getByRole('button', { name: '+ Ziffer' }));
    fireEvent.change(form.getByLabelText('Ziffer 1'), { target: { value: '3.4' } });
    fireEvent.change(form.getByLabelText('Eigene Notiz 1'), { target: { value: 'Rampen: mit Bauherrschaft klären' } });
    fireEvent.click(form.getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    const sent = calls.find((c) => c.method === 'POST')!.body as Record<string, unknown>;
    expect(sent).toMatchObject({
      code: 'SIA 500',
      edition: '2009',
      title: 'Hindernisfreie Bauten',
      topics: ['Hindernisfrei', 'Rampen'],
      sections: [{ ziffer: '3.4', titel: '', notiz: 'Rampen: mit Bauherrschaft klären' }],
    });
    expect(await screen.findByText('andere Seite')).toBeInTheDocument(); // went on to /normen/n9
  });
});

describe('NormDetailPage', () => {
  const detail = {
    ...SAMPLE_NORM,
    status: 'ersetzt',
    replaced_by_id: 'n2',
    projects: [{ id: 'p1', number: '2402', name: 'Kita Brunnen', status: 'aktiv' }],
    editions: [
      { id: 'n2', edition: '2024', status: 'gültig' },
      { id: 'n1', edition: '2010', status: 'ersetzt' },
    ],
  };

  it('shows the Planschild, the office notes, the replacement and the projects', async () => {
    fakeServer({
      'GET /api/norms/n1': detail,
      'GET /api/alerts': [{ id: 'a1', kind: 'norm_replaced', title: '2402 Kita Brunnen: SIA 358:2010 ist ersetzt', body: null, created: '2026-12-20T08:00:00Z', resolved: null, norm_id: 'n1', project_id: 'p1', watch_id: null }],
      'GET /api/watches': [],
    });
    renderAt('/normen/n1', '/normen/:id', <NormDetailPage />);
    expect(await screen.findByText('Büro: bei Kita immer prüfen')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'SIA 358:2024' })[0]).toHaveAttribute('href', '/normen/n2');
    expect(screen.getByText('Kita Brunnen')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Im Viewer öffnen/ })).toHaveAttribute('href', 'https://shop.sia.ch/viewer/358');
    expect(screen.getByText(/ist ersetzt$/)).toBeInTheDocument();
    expect(screen.getByText(/noch nicht mit dem Katalog des Herausgebers verglichen/)).toBeInTheDocument();
    // already replaced: no second "new edition"
    expect(screen.queryByRole('button', { name: 'Neue Ausgabe' })).not.toBeInTheDocument();
  });

  it('shows "not found" for an unknown entry', async () => {
    fakeServer({ 'GET /api/alerts': [], 'GET /api/watches': [] });
    renderAt('/normen/zzz', '/normen/:id', <NormDetailPage />);
    expect(await screen.findByText(/Diese Seite gibt es nicht/)).toBeInTheDocument();
  });

  it('registers a new edition', async () => {
    const calls = fakeServer({
      'GET /api/norms/n1': { ...detail, status: 'gültig', replaced_by_id: null, editions: [{ id: 'n1', edition: '2010', status: 'gültig' }] },
      'GET /api/alerts': [],
      'GET /api/watches': [],
      'POST /api/norms/n1/new-edition': { ...SAMPLE_NORM, id: 'n2', edition: '2024' },
    });
    renderAt('/normen/n1', '/normen/:id', <NormDetailPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Neue Ausgabe' }));
    const form = within(await screen.findByRole('dialog'));
    fireEvent.change(form.getByRole('textbox', { name: /^Neue Ausgabe/ }), { target: { value: '2024' } });
    fireEvent.click(form.getByRole('button', { name: 'Ausgabe erfassen' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({ edition: '2024' }));
  });
});
