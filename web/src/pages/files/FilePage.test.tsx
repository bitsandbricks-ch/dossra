import { MantineProvider } from '@mantine/core';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { theme } from '../../theme';
import { FilePage } from './FilePage';
import { fileHref } from './api';
import { markTerms } from './TextPages';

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

const DETAILS = {
  id: 'f1', name: 'Brandschutzkonzept.pdf', title: null, ext: 'pdf', size: 2_400_000, modified: '2025-04-03T10:00:00Z',
  path: 'Projekte/2401_Muster/04_Ausfuehrung/Brandschutzkonzept.pdf', folder: 'Projekte/2401_Muster/04_Ausfuehrung',
  source: { id: 's1', name: 'NAS', provider: 'smb.share' }, open_url: 'smb://nas/Projekte/2401_Muster/04_Ausfuehrung/Brandschutzkonzept.pdf',
  project: { id: 'p1', number: '2401', name: 'Wohnhaus Muster', phase: 'Ausführung' },
  status: 'indexed', note: null, ocr: true, page_count: 18, indexed_at: '2026-12-21T10:00:00Z',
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
    <MantineProvider theme={theme} forceColorScheme="light">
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
});
afterEach(() => vi.unstubAllGlobals());

test('shows the title block, path, project and the PDF at the hit page', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  renderAt('/dateien/f1?q=holz&seite=7');
  expect(await screen.findByRole('heading', { name: 'Brandschutzkonzept.pdf' })).toBeInTheDocument();
  expect(screen.getByTestId('pdf')).toHaveTextContent('/api/files/f1/preview @ 7');
  expect(screen.getByText('Texterkennung')).toBeInTheDocument(); // text layer from OCR
  expect(screen.getByText('NAS/Projekte/2401_Muster/04_Ausfuehrung/Brandschutzkonzept.pdf')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: '2401 Wohnhaus Muster' })).toHaveAttribute('href', '/projekte/p1');
  expect(screen.getByRole('link', { name: 'Im Finder öffnen' })).toHaveAttribute('href', DETAILS.open_url);
  expect(screen.getByRole('link', { name: 'Herunterladen' })).toHaveAttribute('href', '/api/files/f1/download');
  expect(screen.getByRole('link', { name: /Zurück zu den Treffern/ })).toHaveAttribute('href', '/?q=holz');
});

test('lists pages with hits, marks words without HTML, and jumps to a page', async () => {
  mockFetch({ '/api/files/f1': DETAILS, '/api/files/f1/search': SEARCH });
  renderAt('/dateien/f1?q=holz');
  const hit = await screen.findByRole('button', { name: /S\. 9/ });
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
  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/dateien/f1?q=beton'));
  expect(await screen.findByText('In dieser Datei nicht gefunden.')).toBeInTheDocument();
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
  expect(await screen.findByText('Holz', { selector: 'mark' })).toBeInTheDocument();
  expect(screen.getByText('Gelesener Text')).toBeInTheDocument();
  expect(screen.queryByTestId('pdf')).not.toBeInTheDocument();
});

test('markTerms and fileHref', () => {
  expect(markTerms('Holz und HOLZBAU', ['holz'])).toEqual([
    { text: 'Holz', hit: true }, { text: ' und ', hit: false }, { text: 'HOLZ', hit: true }, { text: 'BAU', hit: false },
  ]);
  expect(markTerms('a.b', ['.b'])).toEqual([{ text: 'a', hit: false }, { text: '.b', hit: true }]);
  expect(fileHref('f1', 'holz bau', 3)).toBe('/dateien/f1?q=holz+bau&seite=3');
  expect(fileHref('f1')).toBe('/dateien/f1');
});
