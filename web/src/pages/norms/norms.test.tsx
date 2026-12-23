import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { normLabel, splitList, type GrundlageRow } from './api';
import { NormDetailPage } from './NormDetailPage';
import { GrundlagenPage, groupRows } from './GrundlagenPage';
import { fakeServer, renderAt, SAMPLE_NORM, type Call } from './testing';

afterEach(() => vi.unstubAllGlobals());

// pdf.js does not run in jsdom: the viewer only says which document it would show.
vi.mock('../files/PdfViewer', () => ({
  PdfViewer: ({ url }: { url: string }) => <div data-testid="pdf">{url}</div>,
}));

describe('helpers', () => {
  it('writes number and edition the Swiss way', () => {
    expect(normLabel({ code: 'SIA 181', edition: '2020' })).toBe('SIA 181:2020');
    expect(normLabel({ code: 'VKF-BSR 16-15', edition: null })).toBe('VKF-BSR 16-15');
  });

  it('splits lists on semicolons and commas', () => {
    expect(splitList('Holz; Brandschutz, Fassade ;')).toEqual(['Holz', 'Brandschutz', 'Fassade']);
  });
});

const LIST = {
  total: 3,
  packs: { bau_ch: 1, recht_ch: 1, technik: 0, eu_recht: 0, eigene: 0, vertraege: 1 },
  publishers: { Büro: 1, Fedlex: 1, SIA: 1 },
  rows: [
    { id: 'n1', code: 'SIA 265', edition: '2021', title: 'Holzbau', publisher: 'SIA', pack: 'bau_ch', status: 'gültig',
      text: 'register', verified: false, cited: 48, note: null, deadline: null },
    { id: 'n2', code: 'SR 220', edition: 'Stand 01.01.2026', title: 'Obligationenrecht (OR)', publisher: 'Fedlex',
      pack: 'recht_ch', status: 'gültig', text: 'volltext', verified: false, cited: 31,
      note: 'Änderung per 01.01.2027 beschlossen', deadline: null },
    { id: 'n3', code: 'V-2311-04', edition: 'Rügefrist', title: 'Werkvertrag Holzbau', publisher: 'Büro', pack: 'vertraege',
      status: 'gültig', text: 'index', verified: false, cited: 0, note: 'Frist in 98 Tagen, Erinnerung am 27.02.',
      deadline: '2027-03-29' },
  ],
};

const DETAIL = {
  ...SAMPLE_NORM, id: 'n1', code: 'SIA 265', edition: '2021', title: 'Holzbau', pack_label: 'Bau CH', source: 'shop.sia.ch',
  file_id: null, folder: null, upload_url: null, document_url: null, previous: 'SIA 265 2012', newer: null, alerts: [], note: null, watched: false,
  cited: { count: 48, files: [{ id: 'f1', name: 'Statik Holzbau', file_name: 'statik.pdf', ext: 'pdf', where: 'Ziff. 3.1', page: 4 }] },
};

describe('GrundlagenPage', () => {
  it('lists entries with pack, edition, text mode, citations and inline alerts', async () => {
    fakeServer({ 'GET /api/grundlagen': LIST, 'GET /api/grundlagen/n1': DETAIL }, 'member');
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    expect(await screen.findByRole('button', { name: 'Alle 3' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Recht CH 1' })).toBeInTheDocument();
    const table = within(screen.getByRole('table'));
    expect(table.getByText('2021 · gilt')).toBeInTheDocument();
    expect(table.getByText('Rügefrist bis 29.03.2027')).toBeInTheDocument();
    expect(table.getAllByText('nur Register')).toHaveLength(1);
    expect(table.getByText('Volltext-Link')).toBeInTheDocument();
    expect(table.getByText('Volltext im Index')).toBeInTheDocument();
    expect(table.getByText('48')).toBeInTheDocument();
    expect(table.getByText('● Änderung per 01.01.2027 beschlossen')).toBeInTheDocument();
    expect(table.getByText('—')).toBeInTheDocument(); // contracts are not counted
    // The first row is shown in the panel; members get no admin buttons and no "Änderungen verfolgen".
    const panel = within(screen.getByRole('complementary', { name: 'Eintrag' }));
    expect(await panel.findByText('Statik Holzbau')).toBeInTheDocument();
    expect(panel.getByText('Ziff. 3.1')).toBeInTheDocument();
    expect(panel.getByRole('link', { name: /Statik Holzbau/ })).toHaveAttribute('href', '/dateien/f1?q=%22SIA+265%22&seite=4');
    expect(panel.getByText(/Volltext nur aus der eigenen Kopie/)).toBeInTheDocument();
    expect(panel.queryByRole('button', { name: 'Änderungen verfolgen' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Eintrag erfassen' })).not.toBeInTheDocument();
  });

  it('filters by pack, status and citations through the server', async () => {
    const calls = fakeServer({ 'GET /api/grundlagen': LIST, 'GET /api/grundlagen/n1': DETAIL });
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Verträge und Fristen 1' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('paket=vertraege'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: 'Zitiert in meinen Dateien' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Zitiert' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('zitiert=ja'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: 'Status' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: 'wird ersetzt' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('status=wird+ersetzt'))).toBe(true));
  });

  it('opens a row in the side panel and lets admins follow changes', async () => {
    const calls = fakeServer({
      'GET /api/grundlagen': LIST,
      'GET /api/grundlagen/n1': DETAIL,
      'GET /api/grundlagen/n2': { ...DETAIL, id: 'n2', code: 'SR 220', title: 'Obligationenrecht (OR)', pack: 'recht_ch',
        text: 'volltext', full_text_url: 'https://www.fedlex.admin.ch/eli/cc/27/317_321_377/de', source: 'fedlex.admin.ch',
        cited: { count: 0, files: [] } },
      'POST /api/watches': { id: 'w1' },
    });
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    fireEvent.click(await screen.findByRole('link', { name: 'SR 220' }));
    const panel = within(screen.getByRole('complementary', { name: 'Eintrag' }));
    expect(await panel.findByText('fedlex.admin.ch')).toBeInTheDocument();
    expect(panel.getByText('Nicht gefunden: keine deiner Dateien nennt SR 220.')).toBeInTheDocument();
    expect(panel.getByRole('link', { name: 'Volltext öffnen' })).toHaveAttribute('href', 'https://www.fedlex.admin.ch/eli/cc/27/317_321_377/de');
    fireEvent.click(panel.getByRole('button', { name: 'Änderungen verfolgen' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      norm_id: 'n2', url: 'https://www.fedlex.admin.ch/eli/cc/27/317_321_377/de' }));
  });

  it('lets admins switch an entry back to link-only and set the paid rule', async () => {
    const indexed = { ...DETAIL, id: 'n1', code: 'VKF-BSR 16-15', publisher: 'VKF', paid: false, text: 'index',
      full_text_url: 'https://services2.vkf.ch/x.pdf/content', text_indexed: true, text_status: 'geladen', text_pages: 35,
      text_loaded_at: '2026-12-21T15:00:00Z', licence_note: '© VKF. Frei lesbar auf bsvonline.ch.' };
    const calls = fakeServer({
      'GET /api/grundlagen': LIST,
      'GET /api/grundlagen/n1': indexed,
      'GET /api/grundlagen-einstellungen': { paid_full_text: true },
      'PUT /api/grundlagen-einstellungen': { paid_full_text: false },
      'PATCH /api/norms/n1': { ...indexed, text_indexed: false, text: 'volltext' },
    });
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    const panel = within(await screen.findByRole('complementary', { name: 'Eintrag' }));
    expect(await panel.findByText('35 Seiten im Index, geladen 21.12.2026')).toBeInTheDocument();
    expect(panel.getByText('© VKF. Frei lesbar auf bsvonline.ch.')).toBeInTheDocument();
    fireEvent.click(panel.getByRole('button', { name: 'Nur Link' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ text_indexed: false }));
    fireEvent.click(await screen.findByRole('button', { name: 'Einstellungen' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: /Nur Register/ }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ paid_full_text: false }));
    expect(await screen.findByText('Bezahlte Normen: nur Register')).toBeInTheDocument();
  });

  it('lets admins upload the own PDF copy or link a NAS folder', async () => {
    const calls = fakeServer({
      'GET /api/grundlagen': LIST,
      'GET /api/grundlagen/n1': DETAIL,
      'GET /api/grundlagen-pfade': [{ path: 'Normen/SIA', kind: 'ordner', files: 12 }],
      'PATCH /api/norms/n1': { ...DETAIL, file_path: 'Normen/SIA', text_indexed: true },
    });
    const posted: FormData[] = [];
    const realFetch = globalThis.fetch;
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
      if (url === '/api/norms/n1/datei') {
        posted.push(init!.body as FormData);
        return Promise.resolve(new Response(JSON.stringify({ ...DETAIL, upload_name: 'SIA 265.pdf' }), { status: 200 }));
      }
      return realFetch(url, init);
    });
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    const panel = within(await screen.findByRole('complementary', { name: 'Eintrag' }));
    const file = new File(['%PDF-1.4'], 'SIA 265.pdf', { type: 'application/pdf' });
    fireEvent.change(await panel.findByLabelText('PDF hochladen'), { target: { files: [file] } });
    await waitFor(() => expect((posted[0]?.get('file') as File | undefined)?.name).toBe('SIA 265.pdf'));
    fireEvent.click(panel.getByRole('button', { name: 'Mit NAS verknüpfen' }));
    fireEvent.change(panel.getByLabelText('Datei oder Ordner auf dem NAS'), { target: { value: 'Normen' } });
    fireEvent.click(await panel.findByRole('button', { name: /Normen\/SIA/ }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ file_path: 'Normen/SIA', text_indexed: true }));
  });

  it('says "Nicht gefunden" for an old link to an entry that is gone', async () => {
    fakeServer({ 'GET /api/grundlagen': LIST, 'GET /api/grundlagen/n1': DETAIL }, 'member');
    renderAt('/grundlagen?eintrag=weg&paket=bau_ch', '/grundlagen', <GrundlagenPage />);
    const panel = within(await screen.findByRole('complementary', { name: 'Eintrag' }));
    expect(await panel.findByText('Nicht gefunden')).toBeInTheDocument();
    expect(panel.getByRole('link', { name: 'Zur Liste' })).toHaveAttribute('href', '/grundlagen?paket=bau_ch');
  });

  it('does not break when the server leaves out a list', async () => {
    const { cited: _c, ...noCited } = DETAIL;
    fakeServer({ 'GET /api/grundlagen': LIST, 'GET /api/grundlagen/n1': noCited }, 'member');
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    const panel = within(await screen.findByRole('complementary', { name: 'Eintrag' }));
    expect(await panel.findByText('Nicht gefunden: keine deiner Dateien nennt SIA 265.')).toBeInTheDocument();
  });

  it('filters by provider and groups the rows under provider headings', async () => {
    const calls = fakeServer({ 'GET /api/grundlagen': LIST, 'GET /api/grundlagen/n1': DETAIL });
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    const table = within(await screen.findByRole('table'));
    expect(table.getByText('Fedlex')).toBeInTheDocument(); // the provider under the number
    fireEvent.click(screen.getByRole('button', { name: 'Gruppieren' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Nach Herausgeber' }));
    const headings = await screen.findAllByRole('rowheader');
    expect(headings.map((h) => h.textContent)).toEqual(['Büro 1', 'Fedlex 1', 'SIA 1']);
    fireEvent.click(screen.getByRole('button', { name: 'Herausgeber' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: /^SIA/ }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('herausgeber=SIA'))).toBe(true));
  });

  it('groups rows by provider or pack', () => {
    const rows = LIST.rows as unknown as GrundlageRow[];
    expect(groupRows(rows, null)).toEqual([[null, rows]]);
    expect(groupRows(rows, 'herausgeber').map(([h]) => h)).toEqual(['Büro', 'Fedlex', 'SIA']);
    expect(groupRows(rows, 'paket').map(([h]) => h)).toEqual(['Bau CH', 'Recht CH', 'Verträge und Fristen']);
  });

  it('says "not found" when nothing matches', async () => {
    fakeServer({ 'GET /api/grundlagen': { total: 0, packs: {}, publishers: {}, rows: [] } });
    renderAt('/grundlagen?zitiert=ja', '/grundlagen', <GrundlagenPage />);
    expect(await screen.findByText('Kein Eintrag passt zu diesem Filter.')).toBeInTheDocument();
  });

  it('registers a new entry with its pack and sections (admins)', async () => {
    const calls = fakeServer({ 'GET /api/grundlagen': { total: 0, packs: {}, publishers: {}, rows: [] },
      'POST /api/norms': (c: Call) => ({ ...SAMPLE_NORM, ...(c.body as object), id: 'n9' }) });
    renderAt('/grundlagen', '/grundlagen', <GrundlagenPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Eintrag erfassen' }));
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
      pack: null,
      full_text_url: null,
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

  it('lists the saved AI answers that cite the entry', async () => {
    const calls = fakeServer({
      'GET /api/norms/n1': detail, 'GET /api/alerts': [], 'GET /api/watches': [],
      'GET /api/answers': [{ id: 'a1', question: 'Welche Geländerhöhe gilt?', created: '2026-12-16T09:00:00Z', project: null, chat_id: null, doubted: false, answer: { corrected: false, sources: [{ changed: false }, { changed: false }] } }],
    });
    renderAt('/normen/n1', '/normen/:id', <NormDetailPage />);
    const box = within(await screen.findByRole('region', { name: 'KI-Antworten mit dieser Grundlage' }));
    expect(box.getByRole('link', { name: /Welche Geländerhöhe gilt\?/ })).toHaveAttribute('href', '/?q=Welche+Gel%C3%A4nderh%C3%B6he+gilt%3F&tab=antworten');
    expect(calls.map((c) => c.url)).toContain('/api/answers?norm=n1');
  });

  it('shows the full text and its sources, the citing files and the licence', async () => {
    fakeServer({
      'GET /api/norms/n1': { ...detail, status: 'gültig', replaced_by_id: null },
      'GET /api/grundlagen/n1': {
        ...DETAIL, id: 'n1', code: 'SIA 358', text: 'index', text_indexed: true, text_status: 'geladen', text_pages: 3,
        text_loaded_at: '2026-12-21T10:00:00Z', upload_name: 'SIA 358.pdf', upload_url: '/api/norms/n1/datei',
        file_path: 'Normen/SIA', folder: { path: 'Normen/SIA', source_id: 's1', files: 2 },
        text_files: [{ id: 'f9', name: 'SIA 358.pdf', path: 'Normen/SIA/SIA 358.pdf', pages: 3 }],
        licence_note: 'Eigene Kopie des Büros, Lizenz des Büros.',
      },
      'GET /api/alerts': [],
      'GET /api/watches': [],
    });
    renderAt('/normen/n1', '/normen/:id', <NormDetailPage />);
    expect(await screen.findByText('Volltext und Quellen')).toBeInTheDocument();
    expect(screen.getByText('3 Seiten im Index, geladen 21.12.2026')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'SIA 358.pdf' })).toHaveAttribute('href', '/api/norms/n1/datei');
    expect(screen.getByRole('link', { name: 'Normen/SIA/ (2 Dateien)' })).toHaveAttribute('href', '/?q=*&quelle=s1&ordner=Normen%2FSIA');
    expect(screen.getByRole('link', { name: 'Normen/SIA/SIA 358.pdf' })).toHaveAttribute('href', '/dateien/f9');
    expect(screen.getByText('Eigene Kopie des Büros, Lizenz des Büros.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Statik Holzbau' })).toHaveAttribute('href', '/dateien/f1?q=%22SIA+358%22&seite=4');
    expect(screen.getByText(/Volltext im Index\./)).toBeInTheDocument();
  });

  it('shows the document and the text page by page inline', async () => {
    const calls = fakeServer({
      'GET /api/norms/n1': { ...detail, status: 'gültig', replaced_by_id: null },
      'GET /api/grundlagen/n1': {
        ...DETAIL, id: 'n1', code: 'VKF-BSR 16-15', text: 'index', text_indexed: true, text_status: 'geladen',
        text_pages: 3, document_url: '/api/grundlagen/n1/dokument',
      },
      'GET /api/grundlagen/n1/seiten': (call: Call) => {
        const from = Number(new URL(call.url, 'http://x').searchParams.get('von'));
        return from === 1
          ? { total: 21, hidden: 1, edition: '2015', pages: Array.from({ length: 20 }, (_, i) => ({ no: i + 1, label: `S. ${i + 1}`, text: `Seite ${i + 1}`, file_id: i === 0 ? 'f9' : null })) }
          : { total: 21, hidden: 1, edition: '2015', pages: [{ no: 21, label: 'S. 21', text: 'Fluchtweglänge 35 m', file_id: null }] };
      },
      'GET /api/alerts': [],
      'GET /api/watches': [],
    });
    renderAt('/normen/n1', '/normen/:id', <NormDetailPage />);
    expect(await screen.findByTestId('pdf')).toHaveTextContent('/api/grundlagen/n1/dokument');
    fireEvent.click(screen.getByRole('tab', { name: 'Text' }));
    expect(await screen.findByText('Seite 20')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'S. 1' })).toHaveAttribute('href', '/dateien/f9');
    expect(screen.getByText(/1 Seiten aus Dateien, die du nicht öffnen darfst/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Weitere Seiten (1)' }));
    expect(await screen.findByText('Fluchtweglänge 35 m')).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes('von=21'))).toBe(true);
  });

  it('shows a linked NAS file through the file preview', async () => {
    fakeServer({
      'GET /api/norms/n1': { ...detail, status: 'gültig', replaced_by_id: null },
      'GET /api/grundlagen/n1': { ...DETAIL, id: 'n1', text: 'volltext', file_id: 'f9', document_url: null },
      'GET /api/alerts': [],
      'GET /api/watches': [],
    });
    renderAt('/normen/n1', '/normen/:id', <NormDetailPage />);
    expect(await screen.findByTestId('pdf')).toHaveTextContent('/api/files/f9/preview');
    expect(screen.queryByRole('tab', { name: 'Text' })).not.toBeInTheDocument();
  });

  it('renders an entry whose lists are missing', async () => {
    const { sections: _s, topics: _t, keywords: _k, ...bare } = { ...detail, status: 'gültig', replaced_by_id: null };
    fakeServer({ 'GET /api/norms/n1': { ...bare, projects: undefined, editions: undefined }, 'GET /api/alerts': [], 'GET /api/watches': [] });
    renderAt('/normen/n1', '/normen/:id', <NormDetailPage />);
    expect(await screen.findByText('Noch keine Ziffern erfasst.')).toBeInTheDocument();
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
