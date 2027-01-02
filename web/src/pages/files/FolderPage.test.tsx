import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { mockFetch, renderAt } from '../../test/render';
import { FolderPage, FolderSourcesPage } from './FolderPage';
import { crumbs, folderHref, folderOf, type Folder } from './folders';

function Where() {
  const l = useLocation();
  return <div data-testid="where">{l.pathname + l.search}</div>;
}

function page(url: string) {
  renderAt(
    <>
      <Routes>
        <Route path="/dateien" element={<FolderSourcesPage />} />
        <Route path="/dateien/ordner/:sourceId" element={<FolderPage />} />
        <Route path="*" element={null} />
      </Routes>
      <Where />
    </>,
    url,
  );
}

const FILE = {
  title: null, size: 1000, modified: '2026-06-30T10:00:00+00:00', pages: 18, ocr: false, open_url: null,
  text_searched: true, text_note: null,
};

const FOLDER: Folder = {
  source: { id: 's1', name: 'Demo' },
  path: 'Projekte/2205_MFH/03_Bauprojekt',
  levels: [
    { path: '', folders: [{ name: 'Projekte', path: 'Projekte', files: 40 }] },
    { path: 'Projekte', folders: [{ name: '1701_Schule', path: 'Projekte/1701_Schule', files: 12 },
      { name: '2205_MFH', path: 'Projekte/2205_MFH', files: 28 }] },
    { path: 'Projekte/2205_MFH', folders: [{ name: '03_Bauprojekt', path: 'Projekte/2205_MFH/03_Bauprojekt', files: 9 }] },
    { path: 'Projekte/2205_MFH/03_Bauprojekt', folders: [{ name: 'Pläne', path: 'Projekte/2205_MFH/03_Bauprojekt/Pläne', files: 6 }] },
  ],
  project: { id: 'p1', number: '2205', name: 'MFH Lindenhof' },
  files: [
    { ...FILE, id: 'f1', name: 'Baubeschrieb_v2.pdf', ext: 'pdf' },
    { ...FILE, id: 'f2', name: 'Raumprogramm.docx', ext: 'docx', pages: 6 },
    { ...FILE, id: 'f3', name: 'Grundriss_EG.dwg', ext: 'dwg', text_searched: false, text_note: 'Nur Name durchsuchbar' },
  ],
  more_files: false,
};

const hit = (id: string, path: string, places: number) => ({ id, path, places });

describe('folder browser (board "Idee 7")', () => {
  it('lists the sources with their visible files', async () => {
    mockFetch({ '/api/folders': { sources: [{ id: 's1', name: 'Demo', files: 395 }] } });
    page('/dateien');
    expect(await screen.findByRole('link', { name: 'Demo' })).toHaveAttribute('href', '/dateien/ordner/s1');
    expect(screen.getByText('395')).toBeInTheDocument();
  });

  it('shows the way down as links, the tree, the subfolders and the files, and marks where you came from', async () => {
    mockFetch({ '/api/folders/s1': FOLDER });
    page(`/dateien/ordner/s1?pfad=${encodeURIComponent(FOLDER.path)}&datei=f1`);
    const way = await screen.findByRole('navigation', { name: 'Ordnerpfad' });
    expect(within(way).getByRole('link', { name: 'Demo' })).toHaveAttribute('href', '/dateien/ordner/s1');
    expect(within(way).getByRole('link', { name: '2205_MFH' })).toHaveAttribute('href', '/dateien/ordner/s1?pfad=Projekte%2F2205_MFH');
    expect(within(way).getByText('03_Bauprojekt')).toHaveAttribute('aria-current', 'page');
    // The tree opens the folders on the way down; the others stay closed.
    const tree = screen.getByRole('region', { name: 'Ordner' });
    expect(within(tree).getByRole('link', { name: /1701_Schule/ })).toHaveTextContent('▸');
    expect(within(tree).getByRole('link', { name: /03_Bauprojekt/ })).toHaveAttribute('aria-current', 'page');
    const list = screen.getByRole('region', { name: 'Inhalt von 03_Bauprojekt' });
    expect(within(list).getByText('Eine Ebene hoch: 2205_MFH')).toBeInTheDocument();
    expect(within(list).getByRole('link', { name: 'Pläne' })).toBeInTheDocument();
    expect(within(list).getByText('← von hier gekommen').closest('tr')).toHaveTextContent('Baubeschrieb_v2.pdf');
    expect(within(list).getByText('Nur Name durchsuchbar')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Projekt 2205 MFH Lindenhof/ })).toHaveAttribute('href', '/projekte/p1');
    await userEvent.click(within(list).getByText('Raumprogramm.docx').closest('tr')!);
    expect(screen.getByTestId('where')).toHaveTextContent('/dateien/f2');
  });

  it('with a search: matches per file and subfolder, the rest faded, "Nur Treffer" hides it', async () => {
    const calls = mockFetch({
      '/api/folders/s1': FOLDER,
      '/api/search': { query: 'Holz', documents: 3, pages: 4, took_ms: 3, hits: [
        hit('f1', `${FOLDER.path}/Baubeschrieb_v2.pdf`, 3),
        hit('x1', `${FOLDER.path}/Pläne/A.pdf`, 1), hit('x2', `${FOLDER.path}/Pläne/B/C.pdf`, 1),
      ], norms: [] },
    });
    page(`/dateien/ordner/s1?pfad=${encodeURIComponent(FOLDER.path)}&q=Holz`);
    expect(await screen.findByText('1 von 3 Dateien')).toBeInTheDocument();
    const asked = calls.find((c) => c.url.pathname === '/api/search')!.url.searchParams;
    expect(asked.get('kopien')).toBe('true'); // a folder shows every file, also identical ones
    expect(asked.get('quelle')).toBe('s1');
    expect(asked.get('ordner')).toBe(FOLDER.path);
    const list = screen.getByRole('region', { name: 'Inhalt von 03_Bauprojekt' });
    expect(within(list).getByText('3 Treffer').closest('tr')).toHaveTextContent('Baubeschrieb_v2.pdf');
    expect(within(list).getByText('2 Treffer').closest('tr')).toHaveTextContent('Pläne');
    expect(within(list).getByText('Raumprogramm.docx').closest('tr')).toHaveClass('faded');
    await userEvent.click(screen.getByRole('button', { name: 'Nur Treffer' }));
    expect(within(list).queryByText('Raumprogramm.docx')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Als Suche zeigen' })).toHaveAttribute('href',
      `/?q=Holz&quelle=s1&ordner=${encodeURIComponent(FOLDER.path)}`);
  });

  it('shows the search as a pill, and a click on it shows the folder without the search', async () => {
    mockFetch({
      '/api/folders/s1': FOLDER,
      '/api/search': { query: 'Holz', documents: 0, pages: 0, took_ms: 3, hits: [], norms: [] },
    });
    page(`/dateien/ordner/s1?pfad=${encodeURIComponent(FOLDER.path)}&datei=f1&q=Holz&nur=treffer`);
    expect(await screen.findByText('Hier passt nichts zur Suche.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Suche «Holz» löschen' }));
    expect(screen.getByTestId('where').textContent).toBe(`/dateien/ordner/s1?pfad=${encodeURIComponent(FOLDER.path)}&datei=f1`);
    expect(screen.getByText('Raumprogramm.docx').closest('tr')).not.toHaveClass('faded');
    expect(screen.queryByRole('button', { name: /Suche «/ })).not.toBeInTheDocument();
    // The tree no longer carries the search either.
    expect(screen.getByRole('link', { name: /1701_Schule/ })).toHaveAttribute('href', '/dateien/ordner/s1?pfad=Projekte%2F1701_Schule');
  });

  it('says "nicht gefunden" for a folder the NAS hides, like for one that does not exist', async () => {
    mockFetch({ '/api/folders/s1': new Response(JSON.stringify({ detail: 'Ordner nicht gefunden.' }), { status: 404 }) });
    page('/dateien/ordner/s1?pfad=_Office');
    expect(await screen.findByRole('alert')).toHaveTextContent('Ordner nicht gefunden');
    await waitFor(() => expect(screen.getByRole('link', { name: 'Alle Quellen' })).toHaveAttribute('href', '/dateien'));
  });
});

describe('folder links', () => {
  it('builds folder addresses and crumbs', () => {
    expect(folderOf('A/B/c.pdf')).toBe('A/B');
    expect(folderOf('c.pdf')).toBe('');
    expect(crumbs('A/B')).toEqual([{ name: 'A', path: 'A' }, { name: 'B', path: 'A/B' }]);
    expect(folderHref('s 1', 'A/B', { datei: 'f1', q: 'Holz' })).toBe('/dateien/ordner/s%201?pfad=A%2FB&datei=f1&q=Holz');
    expect(folderHref('s1', '')).toBe('/dateien/ordner/s1');
  });
});
