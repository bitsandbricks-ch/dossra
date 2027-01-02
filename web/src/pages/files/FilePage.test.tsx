import { mediaKind } from '../search/DocumentViewer';
import { MantineProvider } from '@mantine/core';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { theme } from '../../theme';
import { FilePage } from './FilePage';
import { rememberLastSearch } from '../search/lastSearch';
import { fileHref } from './api';
import { markTerms } from './TextPages';
import { detectOs, finderHref, nasCopyText, openAction, toUncPath } from './openOnNas';
import { nasPath } from '../search/useResultNav';
import { backLink, cameFrom, resetLocations, trackLocation } from '../../shell/cameFrom';

// pdf.js needs a real browser (canvas, workers); here the viewer is a stand-in that records what the page asks.
const calls: string[] = [];
vi.mock('./PdfViewer', async () => {
  const { forwardRef, useImperativeHandle } = await import('react');
  return {
    PdfViewer: forwardRef(function Fake(props: { url: string; initialPage?: number | null; initialTerms?: string[] }, ref) {
      useImperativeHandle(ref, () => ({
        find: (t: string[]) => calls.push(`find:${t.join(',')}`),
        next: () => calls.push('next'),
        previous: () => calls.push('previous'),
        goToPage: (n: number) => calls.push(`page:${n}`),
        goToOutline: () => calls.push('outline'),
        zoom: () => calls.push('zoom'),
      }));
      return <div data-testid="pdf" data-terms={(props.initialTerms ?? []).join(',')}>{props.url} @ {props.initialPage ?? '-'}</div>;
    }),
  };
});

// three.js and web-ifc need WebGL and wasm; the stand-in shows the url and lets a test "click" an element.
vi.mock('./IfcViewer', async () => {
  const { forwardRef, useImperativeHandle } = await import('react');
  return {
    IfcViewer: forwardRef(function Fake(
      props: { url: string; initialTerms?: string[]; onSelect?: (e: unknown) => void; onMatches?: (c: number, t: number) => void },
      ref,
    ) {
      useImperativeHandle(ref, () => ({
        find: (t: string[]) => calls.push(`3d-find:${t.join(',')}`),
        next: () => calls.push('3d-next'),
        previous: () => calls.push('3d-previous'),
        fit: () => calls.push('3d-fit'),
      }));
      return (
        <div data-testid="model" data-terms={(props.initialTerms ?? []).join(',')}>
          {props.url}
          <button type="button" onClick={() => props.onMatches?.(1, 2)}>treffer</button>
          <button type="button" onClick={() => props.onSelect?.({
            id: 12, type: 'IfcWall', name: 'Aussenwand 1', longName: null,
            sets: [{ name: 'Pset_WallCommon', props: [{ name: 'FireRating', value: 'EI 30' }] }],
          })}>wand</button>
        </div>
      );
    }),
  };
});

const DETAILS = {
  id: 'f1', name: 'Brandschutzkonzept.pdf', title: null, ext: 'pdf', size: 2_400_000, modified: '2025-04-03T10:00:00Z',
  path: 'Projekte/2401_Muster/04_Ausfuehrung/Brandschutzkonzept.pdf', folder: 'Projekte/2401_Muster/04_Ausfuehrung',
  source: { id: 's1', name: 'NAS', provider: 'smb.share' }, open_url: 'smb://nas/Projekte/2401_Muster/04_Ausfuehrung/Brandschutzkonzept.pdf',
  project: { id: 'p1', number: '2401', name: 'Wohnhaus Muster', phase: 'Ausführung' },
  status: 'indexed', note: null, ocr: true, page_count: 18, searchable: true, indexed_at: '2026-12-21T10:00:00Z',
  preview: { kind: 'pdf', source: 'original', ready: true },
};
const SEARCH = {
  query: 'holz', terms: ['holz'], matches: 3,
  pages: [
    { no: 7, label: '7', count: 2, snippet: '… in <b>Holz</b>elementbau &lt;x&gt; …' },
    { no: 9, label: '9', count: 1, snippet: '… nicht in <b>Holz</b> …' },
  ],
};

function mockFetch(routes: Record<string, unknown>) {
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), 'http://localhost');
    const body = routes[url.pathname];
    if (body === undefined) return new Response(JSON.stringify({ detail: 'Nicht gefunden.' }), { status: 404 });
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
}

function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname + loc.search}</div>;
}

function renderAt(url: string) {
  return render(
    <MantineProvider env="test" theme={theme} forceColorScheme="light">
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/dateien/:id" element={<><FilePage /><Where /></>} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>,
  );
}

beforeEach(() => {
  calls.length = 0;
  resetLocations();
});
afterEach(() => vi.unstubAllGlobals());

/** Pretend the browser runs on this system (jsdom reports neither). */
function onPlatform(platform: string) {
  Object.defineProperty(window.navigator, 'platform', { value: platform, configurable: true });
}
afterEach(() => onPlatform(''));

test('shows the title block, path, project and the PDF at the hit page', async () => {
  onPlatform('MacIntel');
  trackLocation('/?q=holz'); // came from the search results
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  renderAt('/dateien/f1?q=holz&seite=7');
  expect(await screen.findByRole('heading', { name: 'Brandschutzkonzept.pdf' })).toBeInTheDocument();
  await userEvent.click(await screen.findByRole('button', { name: 'Ganzes Dokument' }));
  expect(screen.getByTestId('pdf')).toHaveTextContent('/api/files/f1/preview @ 7');
  expect(screen.getByText('Texterkennung')).toBeInTheDocument(); // text layer from OCR
  expect(document.querySelector('.info-path')).toHaveTextContent('NAS/Projekte/2401_Muster/04_Ausfuehrung/Brandschutzkonzept.pdf');
  // The path is links into the folder browser, and "Im Ordner anzeigen" opens the file's folder (board "Idee 7b").
  expect(screen.getAllByRole('link', { name: '04_Ausfuehrung' })[0].getAttribute('href'))
    .toMatch(/^\/dateien\/ordner\/s1\?pfad=Projekte%2F2401_Muster%2F04_Ausfuehrung&datei=f1/);
  expect(screen.getByRole('link', { name: 'Im Ordner anzeigen' }).getAttribute('href'))
    .toMatch(/^\/dateien\/ordner\/s1\?pfad=Projekte%2F2401_Muster%2F04_Ausfuehrung&datei=f1/);
  expect(screen.getByRole('link', { name: '2401 Wohnhaus Muster' })).toHaveAttribute('href', '/projekte/p1');
  expect(screen.getByRole('link', { name: 'Im Finder öffnen' })).toHaveAttribute('href', DETAILS.open_url);
  expect(screen.getByRole('link', { name: 'Herunterladen' })).toHaveAttribute('href', '/api/files/f1/download');
  expect(screen.getByRole('link', { name: /Zurück zu den Treffern/ })).toHaveAttribute('href', '/?q=holz');
});

test('lists the saved answers that cite the file, and nothing without any', async () => {
  const answer = { id: 'a1', question: 'Welche Geländerhöhe gilt?', created: '2026-12-16T09:00:00Z', project: { id: 'p1', number: '2401', name: 'Wohnhaus Muster' }, chat_id: null, doubted: false, answer: { corrected: false, sources: [{ changed: false }, { changed: false }] } };
  mockFetch({ '/api/files/f1': DETAILS, '/api/answers': Array.from({ length: 7 }, (_, i) => ({ ...answer, id: `a${i}`, question: `Frage ${i}?` })) });
  const { unmount } = renderAt('/dateien/f1');
  const box = within(await screen.findByRole('region', { name: 'KI-Antworten mit dieser Datei' }));
  expect(box.getAllByRole('link')).toHaveLength(5);
  expect(box.getByRole('link', { name: /Frage 0\?.*2 Quellen · unverändert/ })).toHaveAttribute('href', '/?q=Frage+0%3F&projekt=p1&tab=antworten');
  await userEvent.click(box.getByRole('button', { name: 'Alle 7 Antworten anzeigen' }));
  expect(box.getAllByRole('link')).toHaveLength(7);
  unmount();
  mockFetch({ '/api/files/f1': DETAILS, '/api/answers': [] });
  renderAt('/dateien/f1');
  await screen.findByRole('heading', { name: 'Brandschutzkonzept.pdf' });
  expect(screen.queryByText('KI-Antworten mit dieser Datei')).not.toBeInTheDocument();
});

test('lists pages with hits, marks words without HTML, and jumps to a page', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  renderAt('/dateien/f1?q=holz');
  const hit = await screen.findByRole('button', { name: /S\. 9/ });
  await userEvent.click(screen.getByRole('button', { name: 'Ganzes Dokument' }));
  expect(screen.getByText('… in')).toBeInTheDocument();
  expect(screen.getByText(/elementbau <x>/)).toBeInTheDocument(); // escaped text stays text
  // The words are marked in the PDF: handed over at the start, or sent with find() when the PDF was there first.
  expect(calls.includes('find:holz') || screen.getByTestId('pdf').dataset.terms === 'holz').toBe(true);
  await userEvent.click(hit);
  expect(calls).toContain('page:9');
  // pdf.js found nothing (a scan without text layer): the arrows step through the pages from the server.
  expect(screen.getByText('2 / 2 Seiten')).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Nächste Stelle' }));
  expect(calls.at(-1)).toBe('page:7');
});

test('a new search word goes into the address', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': { query: 'beton', terms: ['beton'], matches: 0, pages: [] } });
  renderAt('/dateien/f1');
  const input = await screen.findByLabelText('Wort in der Datei');
  await userEvent.type(input, 'beton{Enter}');
  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/dateien/f1?wort=beton'));
  expect(await screen.findByText('In dieser Datei nicht gefunden.')).toBeInTheDocument();
});

test('the search in the file stays in the file: folders and results keep the search you came with', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  renderAt('/dateien/f1?q=holz');
  const input = await screen.findByLabelText('Wort in der Datei');
  expect(input).toHaveValue('holz'); // starts with the words of the search
  await userEvent.clear(input);
  await userEvent.type(input, 'beton{Enter}');
  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/dateien/f1?q=holz&wort=beton'));
  expect(screen.getByRole('link', { name: 'Im Ordner anzeigen' }).getAttribute('href')).toMatch(/&q=holz$/);
  expect(screen.getByRole('link', { name: /Zurück zu den Treffern/ })).toHaveAttribute('href', '/?q=holz');
  await userEvent.click(screen.getByRole('button', { name: 'Suche in der Datei löschen' }));
  expect(input).toHaveValue('');
  expect(screen.queryByRole('button', { name: /S\. 9/ })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: /Zurück zu den Treffern/ })).toHaveAttribute('href', '/?q=holz');
});

test('the way back leads to the search as it was: the text as typed, the filters and the view', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  const typed = new URLSearchParams({ q: 'Wo steht etwas zu Holz?', typ: 'pdf', ansicht: 'liste' });
  rememberLastSearch('holz', typed);
  renderAt('/dateien/f1?q=holz');
  expect(await screen.findByRole('link', { name: /Zurück zu den Treffern/ })).toHaveAttribute('href', `/?${typed}`);
  cleanup();
  renderAt('/dateien/f1?q=beton'); // another search: only its words are known
  expect(await screen.findByRole('link', { name: /Zurück zu den Treffern/ })).toHaveAttribute('href', '/?q=beton');
  sessionStorage.clear();
});

test('without a search before, a word searched in the file does not filter the folder', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  renderAt('/dateien/f1');
  await userEvent.type(await screen.findByLabelText('Wort in der Datei'), 'holz{Enter}');
  await screen.findByRole('button', { name: /S\. 9/ });
  expect(screen.getByRole('link', { name: 'Im Ordner anzeigen' }).getAttribute('href')).not.toContain('holz');
});

test('a file the NAS hides says so and shows nothing else', async () => {
  mockFetch({});
  renderAt('/dateien/geheim?q=lohn');
  expect(await screen.findByText(/gesperrt oder nicht mehr da/)).toBeInTheDocument();
  expect(screen.queryByTestId('pdf')).not.toBeInTheDocument();
});

test('files without a preview show the text Dossra read, page by page', async () => {
  mockFetch({
    '/api/files/f2': { ...DETAILS, id: 'f2', name: 'modell.ifc', ext: 'ifc', ocr: false, preview: { kind: 'text', source: null, ready: true } },
    '/api/files/f2/search': SEARCH,
    '/api/documents/f2': { pages: [{ no: 1, label: '1', chars: 20 }] },
    '/api/documents/f2/pages/1': { no: 1, label: '1', text: 'Wand aus Holz und Beton' },
  });
  renderAt('/dateien/f2?q=holz');
  await userEvent.click(await screen.findByRole('button', { name: 'Ganzes Dokument' }));
  expect(await screen.findByText('Holz', { selector: 'mark' })).toBeInTheDocument();
  expect(screen.getByText('Gelesener Text')).toBeInTheDocument();
  expect(screen.queryByTestId('pdf')).not.toBeInTheDocument();
});

test('IFC models open in 3D, with no search in the file; a clicked element shows its properties', async () => {
  const user = userEvent.setup();
  mockFetch({
    '/api/files/m1': { ...DETAILS, id: 'm1', name: 'Bank_ARCH.ifc', ext: 'ifc', ocr: false, preview: { kind: 'model', source: 'original', ready: true } },
    '/api/files/m1/search': SEARCH,
    '/api/documents/m1': { pages: [{ no: 1, label: '1', chars: 20 }] },
    '/api/documents/m1/pages/1': { no: 1, label: '1', text: 'Aussenwand aus Holz' },
  });
  renderAt('/dateien/m1?q=holz');
  const model = await screen.findByTestId('model');
  expect(model).toHaveTextContent('/api/files/m1/preview');
  expect(model).toHaveAttribute('data-terms', 'holz');
  expect(screen.getByText('IFC-Modell')).toBeInTheDocument();

  expect(screen.queryByLabelText('Wort in der Datei')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Text' })).not.toBeInTheDocument();

  await user.click(screen.getByText('wand'));
  expect(await screen.findByText('Aussenwand 1')).toBeInTheDocument();
  expect(screen.getByText('EI 30')).toBeInTheDocument();

  await user.click(screen.getByText('Alles zeigen'));
  expect(calls).toContain('3d-fit');
});

test('DXF plans show as a drawing that can be zoomed', async () => {
  const user = userEvent.setup();
  mockFetch({
    '/api/files/d1': { ...DETAILS, id: 'd1', name: 'Grundriss_EG.dxf', ext: 'dxf', ocr: false, preview: { kind: 'drawing', source: 'converted', ready: true } },
  });
  renderAt('/dateien/d1');
  const img = await screen.findByRole('img', { name: /Plan: Grundriss_EG.dxf/ });
  expect(img).toHaveAttribute('src', '/api/files/d1/preview');
  expect(screen.getByText('DXF-Plan')).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Vergrössern' }));
  expect(img.style.width).toBe('150%');
  expect(screen.queryByTestId('pdf')).not.toBeInTheDocument();
});

test('on Windows the button copies the Explorer path instead of a Finder link', async () => {
  const user = userEvent.setup();
  onPlatform('Win32');
  const writeText = vi.fn(async () => undefined);
  Object.defineProperty(window.navigator, 'clipboard', { value: { writeText }, configurable: true });
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  renderAt('/dateien/f1');
  await user.click(await screen.findByRole('button', { name: 'Pfad für Explorer kopieren' }));
  expect(writeText).toHaveBeenCalledWith('\\\\nas\\Projekte\\2401_Muster\\04_Ausfuehrung\\Brandschutzkonzept.pdf');
  expect(await screen.findByText(/im Explorer in die Adresszeile einfügen/)).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: 'Im Finder öffnen' })).not.toBeInTheDocument();
});

test('the open button per system', () => {
  expect(detectOs({ platform: 'MacIntel', userAgent: '' })).toBe('mac');
  expect(detectOs({ platform: 'Win32', userAgent: '' })).toBe('windows');
  expect(detectOs({ platform: '', userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)', userAgentData: { platform: 'Windows' } })).toBe('windows');
  expect(detectOs({ platform: 'iPad', userAgent: 'Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)' })).toBe('other');
  expect(detectOs({ platform: 'Linux x86_64', userAgent: '' })).toBe('other');
  expect(toUncPath('smb://nas/Projekte/2401%20M%C3%BCller/a.pdf')).toBe('\\\\nas\\Projekte\\2401 Müller\\a.pdf');
  expect(toUncPath('/Volumes/Projekte/a.pdf')).toBeNull();
  const url = 'smb://nas/Projekte/a.pdf';
  expect(openAction('mac', url, 'Projekte/a.pdf')).toMatchObject({ label: 'Im Finder öffnen', href: url });
  expect(openAction('windows', url, 'Projekte/a.pdf')).toMatchObject({ label: 'Pfad für Explorer kopieren', href: null, copy: '\\\\nas\\Projekte\\a.pdf' });
  expect(openAction('other', url, 'Projekte/a.pdf')).toMatchObject({ label: null, copy: url });
  expect(openAction('mac', null, 'Projekte/a.pdf')).toMatchObject({ label: null, copy: 'Projekte/a.pdf' });
  // The same rule everywhere a path is copied or a Finder link is shown (search panel, list, context menu, projects).
  expect(nasCopyText(url, 'x', 'windows')).toBe('\\\\nas\\Projekte\\a.pdf');
  expect(nasCopyText(url, 'x', 'mac')).toBe(url);
  expect(nasPath({ open_url: url, source: 'NAS', path: 'Projekte/a.pdf' }, 'windows')).toBe('\\\\nas\\Projekte\\a.pdf');
  expect(nasPath({ open_url: null, source: 'NAS', path: 'Projekte/a.pdf' }, 'windows')).toBe('NAS/Projekte/a.pdf');
  expect(finderHref(url, 'mac')).toBe(url);
  expect(finderHref(url, 'windows')).toBeNull();
});

test('images and videos get a viewer, not the search in the file', async () => {
  const user = userEvent.setup();
  mockFetch({
    '/api/files/i1': { ...DETAILS, id: 'i1', name: 'Baustelle.jpg', ext: 'jpg', ocr: false, preview: { kind: 'image', source: null, ready: true } },
    '/api/files/v1': { ...DETAILS, id: 'v1', name: 'Rundgang.mp4', ext: 'mp4', ocr: false, preview: { kind: 'video', source: null, ready: true } },
  });
  renderAt('/dateien/i1?q=holz');
  const img = await screen.findByRole('img', { name: 'Baustelle.jpg' });
  expect(screen.queryByRole('search')).not.toBeInTheDocument();
  expect(screen.getByText('Eingepasst')).toBeInTheDocument();
  await user.click(img);
  expect(img.style.width).toBe('200%');
  await user.click(screen.getByRole('button', { name: 'Einpassen' }));
  expect(img.style.width).toBe('');
  cleanup();

  renderAt('/dateien/v1');
  const video = await screen.findByLabelText('Rundgang.mp4');
  expect(video.tagName).toBe('VIDEO');
  expect(video).toHaveAttribute('src', '/api/files/v1/preview');
  expect(video).toHaveAttribute('controls');
  expect(screen.queryByRole('search')).not.toBeInTheDocument();
  expect(screen.getByText('Video')).toBeInTheDocument();
});

test('a PDF without read text shows why instead of a search that finds nothing', async () => {
  mockFetch({
    '/api/files/p1': { ...DETAILS, id: 'p1', status: 'pending', ocr: false, page_count: null, searchable: false },
    '/api/files/p2': { ...DETAILS, id: 'p2', status: 'indexed', ocr: false, searchable: false },
  });
  renderAt('/dateien/p1?q=holz');
  expect(await screen.findByText('Im Text noch nicht durchsucht.')).toBeInTheDocument();
  expect(screen.queryByRole('search')).not.toBeInTheDocument();
  expect(screen.queryByText('In dieser Datei nicht gefunden.')).not.toBeInTheDocument();
  expect(screen.getByTestId('pdf')).toBeInTheDocument(); // the viewer stays
  cleanup();

  renderAt('/dateien/p2');
  expect(await screen.findByText('Kein Text gefunden.')).toBeInTheDocument();
  expect(screen.queryByRole('search')).not.toBeInTheDocument();
});

test('the back link names the page the person came from', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  trackLocation('/projekte/p1');
  renderAt('/dateien/f1');
  expect(await screen.findByRole('link', { name: '← Zurück zum Projekt' })).toHaveAttribute('href', '/projekte/p1');
  cleanup();

  resetLocations(); // opened from a bookmark or a pasted link
  renderAt('/dateien/f1');
  expect(await screen.findByRole('link', { name: '← Zur Suche' })).toHaveAttribute('href', '/');
});

test('backLink and cameFrom', () => {
  expect(backLink(null)).toEqual({ to: '/', label: 'Zur Suche' });
  expect(backLink('/')).toEqual({ to: '/', label: 'Zurück zur Suche' });
  expect(backLink('/?q=holz&typ=pdf')).toEqual({ to: '/?q=holz&typ=pdf', label: 'Zurück zu den Treffern' });
  expect(backLink('/gespeichert').label).toBe('Zurück zur Merkliste');
  expect(backLink('/projekte').label).toBe('Zurück zu den Projekten');
  expect(backLink('/normen/n1').label).toBe('Zurück zur Norm');
  expect(backLink('/meldungen').label).toBe('Zurück zu den Meldungen');
  expect(backLink('/admin/quellen/s1').label).toBe('Zurück zum System');
  expect(backLink('/dateien/f0').label).toBe('Zurück zur vorherigen Datei');
  trackLocation('/meldungen');
  expect(cameFrom('/dateien/f1')).toBe('/meldungen'); // first render of the file page, before the shell tracks it
  trackLocation('/dateien/f1');
  expect(cameFrom('/dateien/f1')).toBe('/meldungen'); // later renders
});

test('markTerms and fileHref', () => {
  expect(markTerms('Holz und HOLZBAU', ['holz'])).toEqual([
    { text: 'Holz', hit: true }, { text: ' und ', hit: false }, { text: 'HOLZ', hit: true }, { text: 'BAU', hit: false },
  ]);
  expect(markTerms('a.b', ['.b'])).toEqual([{ text: 'a', hit: false }, { text: '.b', hit: true }]);
  expect(fileHref('f1', 'holz bau', 3)).toBe('/dateien/f1?q=holz+bau&seite=3');
  expect(fileHref('f1')).toBe('/dateien/f1');
});

test('the search side panel shows images, videos and IFC models themselves, not their text', () => {
  expect(mediaKind('JPG')).toBe('image');
  expect(mediaKind('mov')).toBe('video');
  expect(mediaKind('IFC')).toBe('model');
  expect(mediaKind('pdf')).toBeNull();
});

test('with hits, the preview shows only the part of the page around each hit, with no scroll bar', async () => {
  mockFetch({
    '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH,
    '/api/documents/f1/pages/7': { no: 7, label: '7', text: 'Wände in Holzelementbau, Bekleidung EI 30.' },
    '/api/documents/f1/pages/9': { no: 9, label: '9', text: 'Treppenhaus nicht in Holz.' },
  });
  renderAt('/dateien/f1?q=holz&seite=9');
  // Starts at the page the search opened (seite=9), the second hit.
  expect(await screen.findByText(/Treffer 2 von 2/)).toBeInTheDocument();
  expect(await screen.findByText('Holz', { selector: 'mark' })).toBeInTheDocument();
  expect(screen.queryByTestId('pdf')).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Nächster Treffer →' }));
  expect(await screen.findByText(/Treffer 1 von 2/)).toBeInTheDocument();
  expect(await screen.findByText('Holz', { selector: 'mark', exact: false })).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Ganze Seite ansehen' }));
  expect(screen.getByTestId('pdf')).toHaveTextContent('@ 7');
});

test('the details show key figures and the facts read from the file, without empty rows', async () => {
  mockFetch({
    '/api/files/f1': { ...DETAILS, meta: { author: 'Bauleitung', program: 'Archicad 27', page_format: 'A1 quer', scale: '1:100',
      plan_number: '2417-AR-201', plan_index: 'C', words: 5840, language: 'Deutsch' }, visible_to: ['Projekte', 'Bauleitung'], copies: 2 },
    '/api/files/f1/search': SEARCH,
  });
  renderAt('/dateien/f1');
  const info = await screen.findByRole('complementary', { name: 'Dateidetails' });
  const figures = [...info.querySelectorAll('.key-figure')].map((x) => x.textContent);
  expect(figures).toEqual(['A1quer', '1:100Massstab', 'CIndex']);
  expect(within(info).getByText('2417-AR-201')).toBeInTheDocument();
  expect(within(info).getByText('Archicad 27')).toBeInTheDocument();
  expect(within(info).getByText('Projekte, Bauleitung')).toBeInTheDocument();
  expect(within(info).getByText('2 weitere Kopien auf dem NAS')).toBeInTheDocument();
  expect(within(info).queryByText('Zuletzt gespeichert von')).not.toBeInTheDocument();
  expect(within(info).queryByText('–')).not.toBeInTheDocument();
});
