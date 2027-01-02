import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import type { SearchHit, SearchResult } from '../../api';
import { mockFetch, renderAt } from '../../test/render';
import { SearchBar } from '../../shell/SearchBar';
import { SearchPage } from './SearchPage';

const HIT: SearchHit = {
  id: 'd1', name: 'Brandschutzkonzept.pdf', title: 'Brandschutzkonzept Kindergarten', ext: 'pdf',
  path: 'Projekte/2417_Doppelkindergarten/04_Ausführung/Brandschutzkonzept.pdf', folder: 'Projekte/2417_Doppelkindergarten/04_Ausführung',
  source: 'NAS', source_id: 's1', open_url: 'smb://nas/Projekte/2417_Doppelkindergarten/04_Ausführung/Brandschutzkonzept.pdf',
  snippet: 'Tragende Wände in <b>Holzelementbau</b>, Bekleidung EI 30', page: '7', pages: ['7', '9'],
  modified: '2025-04-03T10:00:00Z', size: 120000, ocr: false,
  project: { id: 'p1', number: '2417', name: 'Doppelkindergarten Brunnen', phase: 'Ausführung' },
};

function result(over: Partial<SearchResult> = {}): SearchResult {
  return { query: 'Holzelementbau', documents: 1, pages: 2, took_ms: 31, error: null, hits: [HIT], norms: [], scope: null, offset: 0, limit: 20, ...over };
}

const OPTIONS = {
  projects: [{ id: 'p1', number: '2417', name: 'Doppelkindergarten Brunnen', status: 'aktiv' }],
  sources: [{ id: 's1', name: 'Projekte' }, { id: 's2', name: 'Archiv' }],
  years: [2025, 2024, 2023],
  ext: ['docx', 'ifc', 'pdf', 'xlsx'],
};

const NORM = { id: 'n1', code: 'SIA 358', edition: '2010', title: 'Geländer und Brüstungen', publisher: 'SIA', status: 'gültig',
  viewer_url: 'https://shop.sia.ch/viewer/358', office_note: 'Bei Kindergärten Ziffer 3.1 beachten.', sections: [{ ziffer: '3.1', titel: 'Höhe' }], verified: false };

const KINDS = [{ key: 'ch.ausschreibungen', name: 'Ausschreibungen' }, { key: 'ch.gwr', name: 'Gebäuderegister (GWR)' }];

const GROUPS = [
  { key: 'ch.ausschreibungen', name: 'Ausschreibungen', module: 'Schweiz', source: 'simap.ch',
    access: { key: 'fair_use', label: 'Fair use', icon: '≈' }, mode: 'feed' as const, total: 1, link: null,
    note: 'Keine amtliche Publikation. Massgebend sind die auf www.simap.ch veröffentlichten Daten.',
    items: [{ id: 'i1', title: 'Neubau Schulhaus Musterdorf', summary: 'Gemeinde Musterdorf', kind: 'Ausschreibung',
      published: '2026-12-14', place: '6430 Schwyz', canton: 'SZ', url: 'https://www.simap.ch/de/project-detail/t1' }] },
  { key: 'ch.gwr', name: 'Gebäuderegister (GWR)', module: 'Schweiz', source: 'BFS / housing-stat',
    access: { key: 'download', label: 'Download, offen', icon: '↓' }, mode: 'link' as const, total: 0, items: [], note: null,
    link: { label: 'Gebäude in Grundstücke suchen', url: '/grundstuecke?q=Schulhaus', external: false } },
];

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

/** The search page with the file page as a stand-in, so links to /dateien/… can be followed. */
function renderResults(r: SearchResult, url = '/?q=Holzelementbau&ansicht=liste') {
  mockFetch({ '/api/search': r, '/api/documents/d1': new Response('{}', { status: 404 }), '/api/documents/d2': new Response('{}', { status: 404 }) });
  return renderAt(
    <Routes>
      <Route path="/" element={<><SearchBar /><SearchPage /><Where /></>} />
      <Route path="/dateien/:id" element={<Where />} />
      <Route path="/dateien/ordner/:sourceId" element={<Where />} />
    </Routes>,
    url,
  );
}

const page = (url: string) => renderAt(<Routes><Route path="/" element={<><SearchBar /><SearchPage /><Where /></>} /></Routes>, url);

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear(); // typed searches are remembered; keep the recent-searches panel out of other tests
});

/** Pretend the browser runs on this system (jsdom reports neither Mac nor Windows). */
function onPlatform(platform: string) {
  Object.defineProperty(window.navigator, 'platform', { value: platform, configurable: true });
}
afterEach(() => onPlatform(''));

describe('search page', () => {
  it('shows public data groups below the files, with the source note and links that carry the search', async () => {
    const calls = mockFetch({
      '/api/search': result(), '/api/search/options': { ...OPTIONS, kinds: KINDS }, '/api/daten/suche': { groups: GROUPS },
    });
    page('/?q=Schulhaus');
    const tenders = await screen.findByRole('region', { name: 'Ausschreibungen' });
    expect(within(tenders).getByRole('link', { name: 'Neubau Schulhaus Musterdorf' })).toHaveAttribute('href', 'https://www.simap.ch/de/project-detail/t1');
    expect(within(tenders).getByText('Ausschreibung · 6430 Schwyz · Gemeinde Musterdorf')).toBeInTheDocument();
    expect(within(tenders).getByText(/Keine amtliche Publikation/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Gebäuderegister (GWR)' })).toHaveAttribute('href', '/grundstuecke?q=Schulhaus');
    expect(screen.getAllByText('Brandschutzkonzept Kindergarten').length).toBeGreaterThan(0);
    const call = calls.find((c) => c.url.pathname === '/api/daten/suche')!;
    expect(call.url.searchParams.get('q')).toBe('Schulhaus');
    expect(call.url.searchParams.get('art')).toBeNull();
  });

  it('Art with only a data part shows that group and no files; it has a tab, also while another tab is open', async () => {
    const calls = mockFetch({
      // Like the server: the file ending "-" (no file kind ticked) matches no file.
      '/api/search': (url: URL) => (url.searchParams.getAll('typ').includes('-')
        ? result({ hits: [], documents: 0, ext_counts: { pdf: 1 } }) : result({ ext_counts: { pdf: 1 } })),
      '/api/search/options': { ...OPTIONS, kinds: KINDS }, '/api/daten/suche': { groups: [GROUPS[0]] },
    });
    page('/?q=Schulhaus&art=ch.ausschreibungen');
    expect(await screen.findByRole('region', { name: 'Ausschreibungen' })).toBeInTheDocument();
    expect(screen.queryByText('Brandschutzkonzept Kindergarten')).not.toBeInTheDocument();
    expect(calls.filter((c) => c.url.pathname === '/api/daten/suche').at(-1)!.url.searchParams.get('art')).toBe('ch.ausschreibungen');
    const tabs = within(screen.getByRole('navigation', { name: 'Ergebnisse' }));
    expect(await tabs.findByRole('button', { name: /Ausschreibungen/, current: 'page' })).toHaveTextContent('1');
    await userEvent.click(tabs.getByRole('button', { name: /Dateien/ }));
    expect(await screen.findByText('Brandschutzkonzept Kindergarten')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Ausschreibungen' })).not.toBeInTheDocument();
    await userEvent.click(tabs.getByRole('button', { name: /Ausschreibungen/ }));
    expect(await screen.findByRole('region', { name: 'Ausschreibungen' })).toBeInTheDocument();
  });

  it('the Art menu lists the data parts before a search', async () => {
    mockFetch({ '/api/search/options': { ...OPTIONS, kinds: KINDS }, '/api/overview': { projects: [] } });
    page('/?art=ch.ausschreibungen');
    await userEvent.click(await screen.findByRole('button', { name: 'Art: Ausschreibungen' }));
    expect(await screen.findByText('Daten aus Bund und Kantonen')).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Gebäuderegister (GWR)' })).not.toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Ausschreibungen' })).toBeChecked();
  });

  it('searches on Enter and puts the query in the address', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/overview': { projects: [] } });
    page('/');
    await userEvent.type(screen.getByLabelText('Suche im Büroarchiv'), 'Holzelementbau{Enter}');
    expect(await screen.findByText('Brandschutzkonzept Kindergarten')).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/?q=Holzelementbau');
    expect(calls.some((c) => c.url.pathname === '/api/search' && c.url.searchParams.get('q') === 'Holzelementbau')).toBe(true);
  });

  it('shows a result as a card: type, relevance, match marked, project, path, pages (board "Karten")', async () => {
    mockFetch({ '/api/search': result({ hits: [{ ...HIT, words: 2, words_found: 2, places: 12, score: 742.4 }] }) });
    page('/?q=Holzelementbau Brandschutz');
    const card = await screen.findByRole('listitem', { name: /Brandschutzkonzept Kindergarten/ });
    const c = within(card);
    expect(c.getByText('PDF')).toBeInTheDocument();
    expect(c.getByText('beide Begriffe · 12 Stellen')).toBeInTheDocument();
    expect(c.getByTitle('Relevanz 742 von 1000')).toBeInTheDocument();
    expect(c.getByText('Holzelementbau').tagName).toBe('MARK');
    expect(c.getByText('2417')).toBeInTheDocument();
    expect(card.querySelector('.card-path')).toHaveTextContent(`NAS/${HIT.path}`);
    // Each folder in the path opens it in the folder browser, with this file marked (board "Idee 7b").
    expect(c.getByRole('link', { name: '04_Ausführung' })).toHaveAttribute('href',
      '/dateien/ordner/s1?pfad=Projekte%2F2417_Doppelkindergarten%2F04_Ausf%C3%BChrung&datei=d1&q=Holzelementbau+Brandschutz');
    expect(c.getAllByText(/^S\. /).map((x) => x.textContent)).toEqual(['S. 7', 'S. 9']);
    expect(screen.getByRole('button', { name: 'Karten' })).toHaveAttribute('aria-pressed', 'true');
  });

  it.each(['karten', 'liste'])('identical files are one result with "N Kopien" that opens them (%s)', async (ansicht) => {
    const copies = [
      { id: 'd8', name: 'Konzept.pdf', path: 'Archiv/2019/Konzept.pdf', source: 'NAS' },
      { id: 'd9', name: 'Konzept (2).pdf', path: 'Archiv/2020/Konzept (2).pdf', source: 'NAS' },
    ];
    renderResults(result({ hits: [{ ...HIT, copies }, { ...HIT, id: 'd2', title: 'Werkplan', copies: [] }] }), `/?q=Holzelementbau&ansicht=${ansicht}`);
    await userEvent.click(await screen.findByRole('button', { name: '2 Kopien' })); // only the first result has the button
    const item = await screen.findByRole('menuitem', { name: 'NAS/Archiv/2020/Konzept (2).pdf' }, { timeout: 3000 });
    expect(screen.getByTestId('where')).not.toHaveTextContent('doc='); // the card's own preview stayed closed
    await userEvent.click(item);
    expect(await screen.findByTestId('where')).toHaveTextContent('/dateien/d9?q=Holzelementbau&seite=7');
  });

  it('switches to the list and back with Karten / Liste', async () => {
    mockFetch({ '/api/search': result() });
    page('/?q=Holzelementbau');
    await screen.findByRole('listitem', { name: /Brandschutzkonzept/ });
    await userEvent.click(screen.getByRole('button', { name: 'Liste' }));
    expect(screen.getByTestId('where')).toHaveTextContent('ansicht=liste');
    expect(await screen.findByRole('row', { name: /Brandschutzkonzept/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Karten' }));
    expect(screen.getByTestId('where')).not.toHaveTextContent('ansicht');
  });

  it('sorts by newest with "Sortieren"', async () => {
    const calls = mockFetch({ '/api/search': result() });
    page('/?q=Holzelementbau');
    await screen.findByRole('listitem', { name: /Brandschutzkonzept/ });
    await userEvent.click(screen.getByRole('button', { name: /Sortieren: Relevanz/ }));
    // The menu can take over a second to open when the whole suite runs in parallel.
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Neueste zuerst' }, { timeout: 3000 }));
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('sort=neu'));
    expect(await screen.findByRole('button', { name: /Sortieren: Neueste/ })).toBeInTheDocument();
    expect(calls.some((x) => x.url.pathname === '/api/search' && x.url.searchParams.get('sort') === 'neu')).toBe(true);
  });

  it('shows projects with matches as cards after the first files, "Nur hier suchen" narrows to one', async () => {
    const second = { ...HIT, id: 'd2', title: 'Werkplan Holzelementbau' };
    const third = { ...HIT, id: 'd3', title: 'Offerte Holzbau' };
    mockFetch({ '/api/search': result({ documents: 3, hits: [HIT, second, third],
      projects: [{ id: 'p1', number: '2417', name: 'Doppelkindergarten Brunnen', phase: 'Ausführung', hits: 3 }] }) });
    page('/?q=Holzelementbau');
    const card = await screen.findByRole('listitem', { name: 'Projekt 2417 Doppelkindergarten Brunnen' });
    expect(within(card).getByText('Ausführung · 3 Treffer')).toBeInTheDocument();
    const items = screen.getAllByRole('listitem').filter((x) => x.classList.contains('result-card'));
    expect(items.indexOf(card)).toBe(2); // after two files
    await userEvent.click(within(card).getByRole('button', { name: 'Nur hier suchen' }));
    expect(screen.getByTestId('where')).toHaveTextContent('projekt=p1');
  });

  it('shows a norm as a card from the register, without norm text', async () => {
    mockFetch({ '/api/search': result({ norms: [NORM] }) });
    page('/?q=Geländer');
    const card = await screen.findByRole('listitem', { name: 'SIA 358, Ausgabe 2010' });
    const c = within(card);
    expect(c.getByText('Norm')).toBeInTheDocument();
    expect(c.getByText(/Aus dem Normenregister, ohne Normtext/)).toBeInTheDocument();
    expect(c.getByRole('link', { name: 'Im SIA-Viewer öffnen' })).toHaveAttribute('href', NORM.viewer_url);
  });

  it('shows a result as a Planliste row: project, page, date, the match marked, open in Finder', async () => {
    onPlatform('MacIntel');
    mockFetch({ '/api/search': result() });
    page('/?q=Holzelementbau&ansicht=liste');
    const row = (await screen.findByText('Brandschutzkonzept Kindergarten')).closest('tr')!;
    const r = within(row);
    expect(r.getByText('2417')).toBeInTheDocument();
    expect(r.getByText('S. 7 · +1')).toBeInTheDocument();
    expect(r.getByText('03.04.2025')).toBeInTheDocument();
    expect(r.getByText('Holzelementbau').tagName).toBe('MARK');
    expect(r.getByRole('link', { name: 'Im Finder öffnen' })).toHaveAttribute('href', HIT.open_url);
    expect(screen.getByText(/Treffer nur aus Ordnern, für die du auf dem NAS Rechte hast/)).toBeInTheDocument();
  });

  it('says "nicht gefunden" and offers the whole archive when filters are on', async () => {
    mockFetch({ '/api/search': result({ hits: [], documents: 0, pages: 0 }) });
    page('/?q=xyz&typ=pdf');
    expect(await screen.findByText('Nicht gefunden')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Im ganzen Archiv suchen' }));
    expect(screen.getByTestId('where')).toHaveTextContent('/?q=xyz');
    expect(screen.getByTestId('where')).not.toHaveTextContent('typ=');
  });

  it('shows the server text when the query cannot be read', async () => {
    mockFetch({ '/api/search': result({ hits: [], error: 'Anführungszeichen nicht geschlossen.' }) });
    page('/?q=%22holz');
    expect(await screen.findByRole('alert')).toHaveTextContent('Anführungszeichen nicht geschlossen.');
  });

  it('sends type filters as file endings; the Dateityp dropdown ticks and unticks them', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/search/options': OPTIONS });
    page('/?q=holz&typ=word,pdf');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    await screen.findByRole('button', { name: 'Geändert' }); // filter choices loaded: nothing changes under the click
    const search = calls.find((c) => c.url.pathname === '/api/search')!;
    expect(search.url.searchParams.getAll('typ')).toEqual(['pdf', 'doc', 'docx', 'docm', 'rtf', 'odt']);
    await userEvent.click(screen.getByRole('button', { name: 'Dateityp: PDF, Word' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: /Word/ }));
    expect(screen.getByTestId('where')).toHaveTextContent('typ=pdf');
    expect(screen.getByTestId('where')).not.toHaveTextContent('word');
  });

  it('shows only files with a Dateityp: no norm rows, no project cards (Mike: norms still showed)', async () => {
    mockFetch({ '/api/search': result({ norms: [NORM],
      projects: [{ id: 'p1', number: '2417', name: 'Doppelkindergarten Brunnen', phase: 'Ausführung', hits: 3 }] }) });
    page('/?q=holz&typ=word');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    expect(screen.queryByText('SIA 358')).toBeNull();
    expect(screen.queryByRole('button', { name: /Nur hier suchen/ })).toBeNull();
    expect(screen.queryByText('Nur hier suchen')).toBeNull();
  });

  // One menu per test: Mantine's menu transitions do not finish reliably in jsdom when several open in a row.
  it.each([
    ['Projekt', /Doppelkindergarten/, 'projekt', 'p1', 'Projekt: 2417 Doppelkindergarten Brunnen'],
    ['Quelle', 'Archiv', 'quelle', 's2', 'Quelle: Archiv'],
    ['Geändert', '2024', 'jahr', '2024', 'Geändert: 2024'],
  ] as const)('filters by %s from its dropdown and sends it to the API', async (pill, item, key, value, applied) => {
    const calls = mockFetch({ '/api/search': result(), '/api/search/options': OPTIONS });
    page('/?q=holz');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    await screen.findByRole('button', { name: 'Geändert' }); // filter choices loaded: nothing changes under the click
    await userEvent.click(await screen.findByRole('button', { name: pill }));
    await userEvent.click(await screen.findByRole('menuitem', { name: item }));
    expect(screen.getByTestId('where')).toHaveTextContent(`${key}=${value}`);
    const last = calls.filter((c) => c.url.pathname === '/api/search').at(-1)!;
    expect(last.url.searchParams.getAll(key)).toEqual([value]);
    expect(await screen.findByRole('button', { name: applied })).toBeInTheDocument();
  });

  it('offers the projects with files in the index, and takes several', async () => {
    const more = { ...OPTIONS, projects: [...OPTIONS.projects, { id: 'p2', number: '1901', name: 'Schulhaus', status: 'archiviert' },
      { id: 'p3', number: '2001', name: 'Ohne Treffer', status: 'aktiv' }, { id: 'p4', number: '2002', name: 'Ohne Dateien', status: 'aktiv', files: false }] };
    const choices = { ext: { pdf: 3 }, sources: [{ id: 's1', name: 'Projekte', hits: 3 }],
      projects: [{ ...OPTIONS.projects[0], hits: 2 }, { ...more.projects[1], hits: 1 }] };
    const calls = mockFetch({ '/api/search': result({ choices }), '/api/search/options': more });
    page('/?q=holz&projekt=p1');
    await userEvent.click(await screen.findByRole('button', { name: 'Projekt: 2417 Doppelkindergarten Brunnen' }));
    const items = (await screen.findAllByRole('menuitem')).slice(1); // the first is "Alle Projekte"
    expect(items.map((x) => x.textContent)).toEqual(['2417 Doppelkindergarten Brunnen2✓', '1901 Schulhaus · archiviert1', '2001 Ohne Treffer0']);
    await userEvent.click(items[1]);
    expect(await screen.findByRole('button', { name: 'Projekt: 2417, 1901' })).toBeInTheDocument();
    expect(calls.filter((c) => c.url.pathname === '/api/search').at(-1)!.url.searchParams.getAll('projekt')).toEqual(['p1', 'p2']);
  });

  it('offers the file types in the index whatever was found, and keeps a chosen one', async () => {
    mockFetch({ '/api/search': result({ choices: { ext: { pdf: 3, dwg: null }, sources: [], projects: [] } }), '/api/search/options': { ...OPTIONS, ext: ['docx', 'dwg', 'ifc', 'pdf', 'skp'] } });
    page('/?q=holz&typ=mail');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    await screen.findByRole('button', { name: 'Geändert' }); // filter choices loaded
    await userEvent.click(screen.getByRole('button', { name: 'Dateityp: E-Mail' }));
    const items = (await screen.findAllByRole('menuitem')).slice(1); // the first is "Alle Typen"
    expect(items.map((x) => x.textContent)).toEqual(['PDF3', 'Word0', 'IFC-Modell0', 'DWG, DXF', 'SKP0', 'E-Mail0✓']);
    await userEvent.click(items[4]);
    expect(screen.getByTestId('where')).toHaveTextContent(/typ=mail(,|%2C)\.skp/);
  });

  it('never lists all file types when the list did not load', async () => {
    mockFetch({ '/api/search': result() });
    page('/?q=holz');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    await userEvent.click(screen.getByRole('button', { name: 'Dateityp' }));
    expect((await screen.findAllByRole('menuitem')).map((x) => x.textContent)).toEqual(['Alle Typen✓']);
    expect(screen.getByText('Liste nicht geladen')).toBeInTheDocument();
  });

  it('loads the list again when a filter menu opens', async () => {
    let ext = ['docx'];
    mockFetch({ '/api/search': result(), '/api/search/options': () => ({ ...OPTIONS, ext }) });
    page('/?q=holz');
    await screen.findByRole('button', { name: 'Geändert' }); // filter choices loaded
    ext = ['docx', 'pdf']; // the index has grown since
    await userEvent.click(screen.getByRole('button', { name: 'Dateityp' }));
    expect(await screen.findByRole('menuitem', { name: /^PDF/ })).toBeInTheDocument();
  });

  it('clears every filter with "Filter zurücksetzen"', async () => {
    mockFetch({ '/api/search': result(), '/api/search/options': OPTIONS });
    page('/?q=holz&projekt=p1&typ=pdf&quelle=s2&jahr=2024&normen=aus');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    await userEvent.click(screen.getByRole('button', { name: 'Filter zurücksetzen' }));
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/\?q=holz$/);
  });

  it('picks the kind of results with the tabs, with counts', async () => {
    const calls = mockFetch({ '/api/search': result({ norms: [NORM], ext_counts: { pdf: 1, ifc: 2 } }), '/api/search/options': OPTIONS });
    page('/?q=Geländer&normen=aus&typ=pdf');
    expect(await screen.findByText('Brandschutzkonzept Kindergarten')).toBeInTheDocument();
    expect(screen.queryByText('SIA 358')).not.toBeInTheDocument(); // older address: normen=aus still works
    const tabs = within(screen.getByRole('navigation', { name: 'Ergebnisse' }));
    expect(tabs.getAllByRole('button').map((x) => x.textContent)).toEqual(['Alle', 'Dateien1', 'Normen1', '3D-Modelle2']); // Bilder: none
    expect(screen.queryByRole('button', { name: /^Art/ })).not.toBeInTheDocument();
    await userEvent.click(tabs.getByRole('button', { name: /Normen/ }));
    expect(screen.getByTestId('where')).toHaveTextContent(/art=normen$/); // Dateityp fits files only
    expect(await screen.findByText('SIA 358')).toBeInTheDocument();
    expect(screen.queryByText('Brandschutzkonzept Kindergarten')).not.toBeInTheDocument();
    await userEvent.click(tabs.getByRole('button', { name: /3D/ }));
    expect(calls.filter((x) => x.url.pathname === '/api/search').at(-1)!.url.searchParams.getAll('typ')).toEqual(['ifc', 'ifczip']);
    await userEvent.click(tabs.getByRole('button', { name: 'Alle' }));
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/\?q=Gel%C3%A4nder$/);
  });

  it('lists matching norms in the result list, register only, before the files', async () => {
    const norm = NORM;
    mockFetch({ '/api/search': result({ norms: [norm] }) });
    page('/?q=Geländer&ansicht=liste');
    const row = await screen.findByRole('row', { name: 'SIA 358, Ausgabe 2010' });
    const r = within(row);
    expect(r.getByText('Nur Verweis')).toBeInTheDocument();
    expect(r.getByText(/Ausgabe ungeprüft/)).toBeInTheDocument();
    expect(r.getByRole('link', { name: 'SIA-Viewer' })).toHaveAttribute('href', norm.viewer_url);
    const rows = screen.getAllByRole('row');
    expect(rows.indexOf(row)).toBeLessThan(rows.findIndex((x) => x.textContent?.includes('Brandschutzkonzept Kindergarten')));
  });

  it('ranks norms among the files by score', async () => {
    const low = { ...HIT, id: 'd2', title: 'Notiz Geländer', score: 1 };
    mockFetch({ '/api/search': result({ hits: [{ ...HIT, score: 9 }, low], norms: [{ ...NORM, score: 5 }] }) });
    page('/?q=Geländer&ansicht=liste');
    const norm = await screen.findByRole('row', { name: 'SIA 358, Ausgabe 2010' });
    const rows = screen.getAllByRole('row');
    const at = (text: string) => rows.findIndex((x) => x.textContent?.includes(text));
    expect(at('Brandschutzkonzept Kindergarten')).toBeLessThan(rows.indexOf(norm));
    expect(rows.indexOf(norm)).toBeLessThan(at('Notiz Geländer'));
    expect(within(rows[at('Notiz Geländer')]).getByText('02')).toBeInTheDocument();
  });

  it('keeps files in view: at most two norms above the first file, the rest behind a link', async () => {
    const norms = [1, 2, 3, 4].map((n) => ({ ...NORM, id: `n${n}`, code: `TEST 90${n}`, title: `TEST 90${n} Holzbau`, publisher: 'VKF', score: 20 - n }));
    mockFetch({ '/api/search': result({ hits: [{ ...HIT, score: 3 }], norms }) });
    page('/?q=Holzbau&ansicht=liste');
    expect(await screen.findByRole('row', { name: 'TEST 901, Ausgabe 2010' })).toBeInTheDocument();
    expect(screen.queryByRole('row', { name: 'TEST 903, Ausgabe 2010' })).not.toBeInTheDocument();
    expect(screen.queryByText('TEST 901 Holzbau')).not.toBeInTheDocument(); // the code is not repeated in the title
    expect(screen.getAllByRole('link', { name: 'Beim Herausgeber' })).toHaveLength(2);
    await userEvent.click(screen.getByRole('button', { name: '2 weitere Normen im Register' }));
    expect(screen.getByTestId('where')).toHaveTextContent('art=normen');
    expect(await screen.findByRole('row', { name: 'TEST 904, Ausgabe 2010' })).toBeInTheDocument();
  });

  it('marks a file found only by its name', async () => {
    mockFetch({ '/api/search': result({ hits: [{ ...HIT, snippet: '', text_searched: false, text_note: 'Wird noch gelesen' }] }) });
    page('/?q=Brandschutzkonzept&ansicht=liste');
    const row = (await screen.findByText('Brandschutzkonzept Kindergarten')).closest('tr')!;
    expect(within(row).getByText('Nur Name durchsucht')).toBeInTheDocument();
    expect(within(row).getByText('Wird noch gelesen')).toBeInTheDocument();
  });

  it('appends the next results with "Weitere Treffer laden" instead of replacing them', async () => {
    const second = { ...HIT, id: 'd2', title: 'Werkplan Holzelementbau' };
    const calls = mockFetch({
      '/api/search': (url: URL) => (url.searchParams.get('offset') === '20'
        ? result({ documents: 21, hits: [second], offset: 20 })
        : result({ documents: 21 })),
    });
    page('/?q=Holzelementbau');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    expect(screen.getByText(/^1 von 21 angezeigt · Position bleibt beim Zurückgehen erhalten$/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Weitere Treffer laden' }));
    expect(await screen.findByText('Werkplan Holzelementbau')).toBeInTheDocument();
    expect(screen.getByText('Brandschutzkonzept Kindergarten')).toBeInTheDocument(); // still there
    expect(calls.filter((c) => c.url.pathname === '/api/search').map((c) => c.url.searchParams.get('offset'))).toEqual(['0', '20']);
    expect(screen.queryByRole('button', { name: 'Weitere Treffer laden' })).not.toBeInTheDocument();
  });

  it('keeps how many results were loaded in the address, so coming back shows them all again', async () => {
    const calls = mockFetch({ '/api/search': result({ documents: 60 }) });
    page('/?q=Holzelementbau');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    await userEvent.click(screen.getByRole('button', { name: 'Weitere Treffer laden' }));
    // The address changes only once the next results have arrived, so wait for it.
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('anzahl=40'));
    // Opening a result keeps the count; a new filter or search starts over.
    await userEvent.click(screen.getByRole('listitem', { name: /Brandschutzkonzept Kindergarten/ }).querySelector('.card-snippet')!);
    expect(screen.getByTestId('where')).toHaveTextContent('anzahl=40');
    expect(calls.filter((c) => c.url.pathname === '/api/search')).toHaveLength(2);
  });

  it('loads as many results as the address asks for at once', async () => {
    const calls = mockFetch({ '/api/search': result({ documents: 60 }) });
    page('/?q=Holzelementbau&anzahl=40');
    await screen.findByText('Brandschutzkonzept Kindergarten');
    const first = calls.find((c) => c.url.pathname === '/api/search')!;
    expect(first.url.searchParams.get('offset')).toBe('0');
    expect(first.url.searchParams.get('limit')).toBe('40');
  });

  it('works with the keyboard: the list is one tab stop, Space previews, arrows move, Enter opens', async () => {
    const second = { ...HIT, id: 'd2', title: 'Werkplan Holzelementbau' };
    renderResults(result({ documents: 2, hits: [HIT, second] }), '/?q=Holzelementbau');
    const first = await screen.findByRole('listitem', { name: /Brandschutzkonzept Kindergarten/ });
    let steps = 0;
    while (document.activeElement !== first && steps++ < 40) await userEvent.tab();
    expect(first).toHaveFocus();
    await userEvent.keyboard(' ');
    expect(screen.getByTestId('where')).toHaveTextContent('doc=d1');
    await userEvent.keyboard('{ArrowDown}');
    const next = screen.getByRole('listitem', { name: /Werkplan Holzelementbau/ });
    expect(next).toHaveFocus();
    await userEvent.tab(); // the list is left with one Tab, not one per result
    expect(next).not.toHaveFocus();
    expect(document.activeElement?.closest('.cards')).toBeNull();
    next.focus();
    await userEvent.keyboard('{Enter}');
    expect(screen.getByTestId('where')).toHaveTextContent('/dateien/d2?q=Holzelementbau&seite=7');
  });

  it('opens the file page on double-click and on a click on the title', async () => {
    renderResults(result(), '/?q=Holzelementbau');
    const row = await screen.findByRole('listitem', { name: /Brandschutzkonzept Kindergarten/ });
    expect(within(row).getByRole('link', { name: 'Brandschutzkonzept Kindergarten' }))
      .toHaveAttribute('href', '/dateien/d1?q=Holzelementbau&seite=7');
    await userEvent.dblClick(row.querySelector('.card-snippet')!);
    expect(screen.getByTestId('where')).toHaveTextContent('/dateien/d1');
  });

  it('has a right-click menu, also with Shift+F10, that copies the NAS path', async () => {
    const write = vi.fn(async () => undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: write }, configurable: true });
    renderResults(result());
    const row = await screen.findByRole('row', { name: /Brandschutzkonzept Kindergarten/ });
    await userEvent.pointer({ keys: '[MouseRight]', target: row.querySelector('.snippet')! });
    const menu = screen.getByRole('menu', { name: 'Aktionen für Brandschutzkonzept Kindergarten' });
    expect(within(menu).getAllByRole('menuitem').map((m) => m.textContent)).toEqual([
      '↗ÖffnenEnter', '⧉In neuem Tab öffnenCtrl+Enter', '◧Vorschau rechtsLeertaste', '▭Im Ordner anzeigen', '↓Herunterladen',
      '⎘NAS-Pfad kopierenCtrl+Shift+C', '🔗Link für Kolleg:innen kopieren', '⌕Nur in Projekt 2417 suchen',
    ]);
    expect(within(menu).getAllByRole('menuitem')[0]).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).toBeNull();
    expect(row).toHaveFocus(); // back on the row
    await userEvent.keyboard('{Shift>}{F10}{/Shift}');
    await userEvent.click(screen.getByRole('menuitem', { name: /NAS-Pfad kopieren/ }));
    expect(write).toHaveBeenCalledWith(HIT.open_url);
    expect(await screen.findByText('NAS-Pfad kopiert', { selector: '[role=status]' })).toBeInTheDocument();
  });

  it('opens the file\'s folder from the menu, with the file marked (board "Idee 7b")', async () => {
    renderResults(result());
    const row = await screen.findByRole('row', { name: /Brandschutzkonzept Kindergarten/ });
    await userEvent.pointer({ keys: '[MouseRight]', target: row.querySelector('.snippet')! });
    await userEvent.click(screen.getByRole('menuitem', { name: /Im Ordner anzeigen/ }));
    expect(screen.getByTestId('where')).toHaveTextContent(
      '/dateien/ordner/s1?pfad=Projekte%2F2417_Doppelkindergarten%2F04_Ausf%C3%BChrung&datei=d1&q=Holzelementbau');
  });

  it('searches only in a folder: "Nur in" chip, subfolders on or off, × removes it', async () => {
    const calls = mockFetch({ '/api/search': result() });
    page('/?q=Holz&quelle=s1&ordner=Projekte%2F2205_MFH%2F03_Bauprojekt');
    const chip = await screen.findByRole('button', { name: /Nur in: 2205_MFH › 03_Bauprojekt/ });
    const asked = () => calls.filter((c) => c.url.pathname === '/api/search').at(-1)!.url.searchParams;
    await waitFor(() => expect(asked().get('ordner')).toBe('Projekte/2205_MFH/03_Bauprojekt'));
    expect(asked().get('unterordner')).toBeNull(); // with subfolders is the default
    await userEvent.click(screen.getByRole('button', { name: /mit Unterordnern/ }));
    await waitFor(() => expect(asked().get('unterordner')).toBe('false'));
    expect(screen.getByTestId('where')).toHaveTextContent('unterordner=nein');
    await userEvent.click(chip);
    expect(screen.getByTestId('where')).not.toHaveTextContent('ordner=');
  });

  it('searches only in the project from the menu', async () => {
    renderResults(result());
    const row = await screen.findByRole('row', { name: /Brandschutzkonzept Kindergarten/ });
    await userEvent.pointer({ keys: '[MouseRight]', target: row.querySelector('.snippet')! });
    await userEvent.click(screen.getByRole('menuitem', { name: /Nur in Projekt 2417 suchen/ }));
    expect(screen.getByTestId('where')).toHaveTextContent('projekt=p1');
  });

  it('opens a document on its best page with the search words marked', async () => {
    mockFetch({
      '/api/search': result(),
      '/api/documents/d1': { id: 'd1', name: 'Brandschutzkonzept.pdf', title: null, path: HIT.path, ext: 'pdf', size: 120000,
        modified: HIT.modified, status: 'indexed', note: null, ocr: true, open_url: null,
        pages: [1, 2, 3, 4, 5, 6, 7, 8, 9].map((no) => ({ no, label: String(no), chars: 100 })) },
      '/api/documents/d1/pages/7': { no: 7, label: '7', text: 'Wände in Holzelementbau mit EI 30.' },
      '/api/files/d1': { id: 'd1', name: 'Brandschutzkonzept.pdf', title: null, ext: 'pdf', size: 120000, modified: HIT.modified,
        path: HIT.path, folder: '', source: { id: 's1', name: 'NAS', provider: 'smb' }, open_url: null,
        project: { id: 'p1', number: '2417', name: 'Doppelkindergarten', phase: 'Ausführung' }, status: 'indexed', note: null,
        searchable: true, ocr: true, page_count: 9, indexed_at: HIT.modified, preview: { kind: 'pdf', source: 'original', ready: true },
        meta: { author: 'Bauleitung', page_format: 'A4 hoch' }, visible_to: ['Projekte'], copies: 1 },
    });
    page('/?q=Holzelementbau');
    await userEvent.click((await screen.findByRole('listitem', { name: /Brandschutzkonzept Kindergarten/ })).querySelector('.card-snippet')!);
    const viewer = await screen.findByRole('region', { name: 'Vorschau' });
    const v = within(viewer);
    expect(await v.findByText(/Text aus der Texterkennung/)).toBeInTheDocument();
    expect(v.getByText('Treffer in der Datei')).toBeInTheDocument();
    expect(v.getByText('1 / 2')).toBeInTheDocument(); // pages 7 and 9 have matches, 7 is shown
    expect(v.getAllByRole('listitem').map((x) => x.textContent)).toEqual(['S. 7', 'S. 9']);
    expect(v.getByRole('listitem', { current: 'page' })).toHaveTextContent('S. 7');
    expect(await v.findByText('Holzelementbau', { selector: 'mark' })).toBeInTheDocument();
    expect(v.getByRole('link', { name: 'Datei öffnen' })).toHaveAttribute('href', '/dateien/d1?q=Holzelementbau&seite=7');
    expect(v.getByRole('link', { name: 'Im Ordner anzeigen' })).toHaveAttribute('href',
      '/dateien/ordner/s1?pfad=Projekte%2F2417_Doppelkindergarten%2F04_Ausf%C3%BChrung&datei=d1&q=Holzelementbau');
    // The same facts as on the file page (FileFacts), in two columns.
    expect(await v.findByText('2417 Doppelkindergarten')).toBeInTheDocument();
    expect(v.getByText('Bauleitung')).toBeInTheDocument();
    expect(v.getByText('A4 hoch')).toBeInTheDocument();
    expect(v.getByText('1 weitere Kopie auf dem NAS')).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('doc=d1');
  });

  it('says a hidden file is locked, without more detail', async () => {
    mockFetch({ '/api/search': result() });
    page('/?q=Holzelementbau&doc=geheim');
    expect(await screen.findByText(/für dein Konto auf dem NAS gesperrt/)).toBeInTheDocument();
  });
});
