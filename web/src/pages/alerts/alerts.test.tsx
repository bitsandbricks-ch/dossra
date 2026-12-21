import { fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fakeServer, renderAt, SAMPLE_NORM } from '../norms/testing';
import { AlertsPage } from './AlertsPage';
import { WatchesPage } from './WatchesPage';

afterEach(() => vi.unstubAllGlobals());

const ALERT = {
  id: 'a1',
  kind: 'norm_replaced',
  title: '2402 Kita Brunnen: SIA 358:2010 ist ersetzt durch SIA 358:2024',
  body: 'Prüfe, welche Ausgabe für das Projekt massgebend ist.',
  created: '2026-12-20T08:00:00Z',
  resolved: null,
  norm_id: 'n1',
  project_id: 'p1',
  watch_id: null,
};

const WATCH = {
  id: 'w1',
  name: 'VKF Brandschutzvorschriften',
  url: 'https://www.bsvonline.ch/de/vorschriften/',
  norm_id: 'n1',
  enabled: true,
  last_checked: '2026-12-20T08:00:00Z',
  last_changed: null,
  status: 'ok (200)',
  source: 'seite',
  auto: false,
  version: null,
};

const AUTO_WATCH = {
  ...WATCH,
  id: 'w3',
  name: 'SR 700 Raumplanungsgesetz (RPG)',
  url: 'https://www.fedlex.admin.ch/eli/cc/1979/1573_1573_1573/de',
  status: 'ok, Fassung gültig ab 01.07.2026',
  source: 'fedlex',
  auto: true,
  version: '2026-07-01',
};

describe('AlertsPage', () => {
  it('lists open alerts with links to the norm and the project, and marks one done', async () => {
    let open = [ALERT];
    const calls = fakeServer({
      'GET /api/alerts': () => open,
      'GET /api/norms': [SAMPLE_NORM],
      'POST /api/alerts/a1/resolve': () => {
        open = [];
        return { ok: true };
      },
    });
    renderAt('/meldungen', '/meldungen', <AlertsPage />);
    expect(await screen.findByText(ALERT.title)).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'SIA 358:2010' })).toHaveAttribute('href', '/normen/n1');
    expect(screen.getByRole('link', { name: 'Projekt' })).toHaveAttribute('href', '/projekte/p1');
    fireEvent.click(screen.getByRole('button', { name: 'Erledigt' }));
    expect(await screen.findByText('Alles erledigt')).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'POST' && c.url === '/api/alerts/a1/resolve')).toBe(true);
  });

  it('shows the server message when someone may not mark it done', async () => {
    fakeServer({
      'GET /api/alerts': [ALERT],
      'GET /api/norms': [],
      'POST /api/alerts/a1/resolve': () =>
        Response.json({ detail: 'Nur die Projektleitung oder Administratoren können das erledigen.' }, { status: 403 }),
    }, 'member');
    renderAt('/meldungen', '/meldungen', <AlertsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Erledigt' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Nur die Projektleitung');
  });

  it('asks the server for all alerts and for one kind', async () => {
    const calls = fakeServer({ 'GET /api/alerts': [], 'GET /api/norms': [] });
    renderAt('/meldungen', '/meldungen', <AlertsPage />);
    await screen.findByText('Alles erledigt');
    fireEvent.click(screen.getByRole('button', { name: 'Alle' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('open_only=false'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: 'Seite geändert' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('kind=watch_changed'))).toBe(true));
  });
});

describe('WatchesPage', () => {
  it('lists watched pages with their norm, and pauses one', async () => {
    const calls = fakeServer({
      'GET /api/watches': [WATCH],
      'GET /api/norms': [SAMPLE_NORM],
      'PATCH /api/watches/w1': { ok: true },
    });
    renderAt('/meldungen/seiten', '/meldungen/seiten', <WatchesPage />);
    expect(await screen.findByText('VKF Brandschutzvorschriften')).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'SIA 358:2010' })).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('VKF Brandschutzvorschriften beobachten'));
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ enabled: false }));
  });

  it('adds a page and can start a check now', async () => {
    const calls = fakeServer({
      'GET /api/watches': [],
      'GET /api/norms': [],
      'POST /api/watches': { id: 'w2' },
      'POST /api/watches/check': { queued: true },
    });
    renderAt('/meldungen/seiten', '/meldungen/seiten', <WatchesPage />);
    expect(await screen.findByText('Es wird noch keine Seite beobachtet.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Jetzt prüfen' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Prüfung gestartet');

    fireEvent.click(screen.getByRole('button', { name: 'Seite hinzufügen' }));
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Baugesetz SZ' } });
    fireEvent.change(screen.getByLabelText(/^Adresse/), { target: { value: 'https://www.sz.ch/baugesetz' } });
    fireEvent.click(screen.getByRole('button', { name: 'Hinzufügen' }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST' && c.url === '/api/watches')?.body).toEqual({
        name: 'Baugesetz SZ', url: 'https://www.sz.ch/baugesetz', norm_id: null,
      }),
    );
  });

  it('shows source and version of laws Dossra watches by itself; those cannot be deleted', async () => {
    fakeServer({ 'GET /api/watches': [AUTO_WATCH, WATCH], 'GET /api/norms': [SAMPLE_NORM] });
    renderAt('/meldungen/seiten', '/meldungen/seiten', <WatchesPage />);
    expect(await screen.findByText('Fedlex · automatisch · gültig ab 01.07.2026')).toBeInTheDocument();
    expect(screen.getByText('aus Grundlagen')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Löschen' })).toHaveLength(1);
  });

  it('members see the list without admin controls', async () => {
    fakeServer({ 'GET /api/watches': [WATCH], 'GET /api/norms': [] }, 'member');
    renderAt('/meldungen/seiten', '/meldungen/seiten', <WatchesPage />);
    await screen.findByText('VKF Brandschutzvorschriften');
    expect(screen.queryByRole('button', { name: 'Seite hinzufügen' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('VKF Brandschutzvorschriften beobachten')).toBeDisabled();
  });
});
