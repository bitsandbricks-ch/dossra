import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { mockFetch, renderAt } from '../../test/render';
import { DEFAULT_FEATURES } from '../../features';
import { sectionFor, sectionsFor, searchPathFor } from '../../shell/nav';
import { billLine, money, StartPage } from './StartPage';
import type { Start } from './api';

afterEach(() => vi.unstubAllGlobals());

const START: Start = {
  today: '2026-12-21',
  tax: {
    year: 2026, canton: 'SZ', deadline: '31.03.2027', ready: 4, total: 6,
    note: 'Säule 3a: Höchstbetrag 2026 laut ESTV erreicht.',
    links: [{ label: 'DBG Art. 33', href: 'https://www.fedlex.admin.ch/x' }, { label: 'Wegleitung SZ 2026', href: 'https://www.sz.ch/x' }],
    items: [
      { id: 't1', label: 'Lohnausweis 2026', detail: 'Arbeitgeber', base_detail: 'Arbeitgeber', status: 'fehlt', found: 0, expected: 1, query: 'Lohnausweis', files: [] },
      { id: 't2', label: 'Säule 3a Bescheinigung', detail: "Bank · 7'258 CHF", base_detail: 'Bank', status: 'gefunden', found: 1, expected: 1, query: '"Säule 3a"', files: [{ id: 'd1', name: '3a.pdf', path: 'Steuern/3a.pdf' }] },
      { id: 't3', label: 'Kontoauszüge 31.12.', detail: '2 Konten', base_detail: '2 Konten', status: 'teilweise', found: 1, expected: 2, query: 'Kontoauszug', files: [{ id: 'd2', name: 'k.pdf', path: 'k.pdf' }] },
    ],
  },
  bills: [
    { id: 'b1', name: 'strom.pdf', creditor: 'Elektrizitätswerk', amount: 184.5, currency: 'CHF', due: '2026-12-31', paid: null },
    { id: 'b2', name: 'wasser.pdf', creditor: 'Gemeinde Wasser', amount: 96, currency: 'CHF', due: '2026-12-15', paid: '2026-12-14' },
  ],
  deadlines: [{ id: 'f1', kind: 'vertrag', title: 'Handyabo', due: '2027-02-28', note: null, document_id: null, detail: 'kündbar bis 28.02.2027', until: 'in 69 T.' }],
  photos: { years: 3, label: 'Ferien Engadin', folder: 'Fotos/2023-12 Ferien Engadin', count: 42, photos: [{ id: 'p1', name: 'IMG_1.jpg' }] },
  cleanup: { duplicates: { groups: 3, bytes: 186 * 1024 ** 3 }, screenshots: { count: 3412, bytes: 9 * 1024 ** 3 },
    backups: { count: 1, bytes: 388 * 1024 ** 3, largest: { name: 'Laptop-2021', path: 'Backups/Laptop-2021', bytes: 388 * 1024 ** 3 } } },
};

const HOME = { address: 'Musterweg 1', found: true, note: null, facts: [
  { key: 'solar', label: 'Solarpotenzial Dach', value: 'sehr gut', source: 'BFE', map: 'https://map.geo.admin.ch/x' },
  { key: 'radon', label: 'Radon', value: 'geringes Risiko', source: 'BAG', map: 'https://map.geo.admin.ch/y' },
] };

describe('privat Start page', () => {
  it('shows the tax folder, bills, deadlines, photos, clean-up and home facts', async () => {
    mockFetch({ '/api/home/start': START, '/api/home/zuhause': HOME });
    renderAt(<StartPage />);
    const tax = await screen.findByRole('region', { name: 'Steuerordner 2026' });
    expect(within(tax).getByText('Kanton SZ · Abgabe bis 31.03.2027')).toBeInTheDocument();
    expect(within(tax).getByText('4 von 6 bereit')).toBeInTheDocument();
    expect(within(tax).getByText('fehlt noch')).toBeInTheDocument();
    expect(within(tax).getByText('1 von 2')).toBeInTheDocument();
    expect(within(tax).getByText("Bank · 7'258 CHF")).toBeInTheDocument();
    expect(within(tax).getByRole('link', { name: 'Wegleitung SZ 2026' })).toHaveAttribute('href', 'https://www.sz.ch/x');
    expect(within(tax).getByRole('link', { name: 'Alles als ZIP für die Steuererklärung' })).toHaveAttribute('href', '/api/home/steuern/zip');
    expect(within(tax).getByText('Nachschlagen, keine Steuerberatung.')).toBeInTheDocument();
    expect(screen.getByText('fällig 31.12. · 184.50 CHF')).toBeInTheDocument();
    expect(screen.getByText('in 69 T.')).toBeInTheDocument();
    expect(screen.getByText('Heute vor 3 Jahren: Ferien Engadin · 42 Fotos')).toBeInTheDocument();
    expect(screen.getByText('Laptop-2021 · 388 GB')).toBeInTheDocument();
    expect(screen.getByText("3'412 · 9,0 GB")).toBeInTheDocument();
    expect(await screen.findByText('sehr gut')).toBeInTheDocument();
  });

  it('marks a bill as paid', async () => {
    const calls = mockFetch({ '/api/home/start': START, '/api/home/zuhause': HOME, '/api/home/rechnungen/b1': { ok: true } });
    renderAt(<StartPage />);
    await userEvent.click(await screen.findByRole('button', { name: /Elektrizitätswerk: offen/ }));
    await waitFor(() => expect(calls.some((c) => c.url.pathname === '/api/home/rechnungen/b1')).toBe(true));
    const put = calls.find((c) => c.url.pathname === '/api/home/rechnungen/b1')!;
    expect(put.init?.method).toBe('PUT');
    expect(JSON.parse(String(put.init?.body))).toEqual({ paid: true });
  });

  it('says when the home address is missing', async () => {
    mockFetch({ '/api/home/start': START, '/api/home/zuhause': { address: null, found: false, facts: [], note: 'Keine Adresse eingetragen (DOSSRA_HOME_ADDRESS).' } });
    renderAt(<StartPage />);
    expect(await screen.findByText(/Keine Adresse eingetragen/)).toBeInTheDocument();
  });
});

describe('privat navigation', () => {
  it('has the home sections and moves the search to /suche', () => {
    const privat = sectionsFor(DEFAULT_FEATURES, 'privat');
    expect(privat.filter((s) => !s.hidden).map((s) => s.label)).toEqual(['Start', 'Suche', 'Chat', 'Dateien', 'Tags', 'Fotos', 'Steuern', 'Fristen', 'Grundlagen', 'System']);
    expect(sectionsFor(DEFAULT_FEATURES, 'buero')[0].label).toBe('Suche');
    expect(sectionFor('/steuern', privat).title).toBe('Steuern');
    expect(sectionFor('/', privat).title).toBe('Start');
    expect(searchPathFor('privat')).toBe('/suche');
    expect(searchPathFor(undefined)).toBe('/');
  });

  it('formats bills like the mock', () => {
    expect(money(1096)).toBe("1'096.00");
    expect(billLine(START.bills[1])).toBe('bezahlt 14.12. · 96.00 CHF');
  });
});
