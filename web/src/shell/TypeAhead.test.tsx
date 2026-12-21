import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import type { SearchHit, SearchResult } from '../api';
import { mockFetch, renderAt } from '../test/render';
import { SearchBar } from './SearchBar';
import { complete, completions, recentSearches, rememberSearch } from './TypeAhead';

const HIT = {
  id: 'd1', name: 'Baubeschrieb.pdf', title: 'Baubeschrieb MFH Lindenhof', ext: 'pdf', path: 'P/Baubeschrieb.pdf', folder: 'P',
  source: 'NAS', open_url: null, snippet: 'Fassade in <b>Holzelementbau</b>, vorgefertigt', page: '4', pages: ['4'],
  modified: '2025-04-03T10:00:00Z', size: 1, ocr: false, project: { id: 'p1', number: '2205', name: 'MFH Lindenhof', phase: 'Ausführung' },
} as SearchHit;
const RESULT: SearchResult = {
  query: 'holzel', documents: 24, pages: 30, took_ms: 5, error: null, hits: [HIT], scope: null, offset: 0, limit: 20,
  norms: [{ id: 'n1', code: 'SIA 265', edition: '2021', title: 'Holzbau', publisher: 'SIA', status: 'gültig', viewer_url: null,
    office_note: null, sections: [], verified: true }],
  projects: [{ id: 'p1', number: '2205', name: 'MFH Lindenhof', phase: 'Ausführung', hits: 11 }],
  ext_counts: { pdf: 24 },
};

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

const at = (url: string) => renderAt(
  <Routes><Route path="*" element={<><SearchBar /><Where /></>} /></Routes>, url);

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

test('the search page follows the field as you type, without Enter', async () => {
  mockFetch({ '/api/search': RESULT, '/api/search/options': { projects: [], sources: [], years: [] } });
  at('/');
  await userEvent.type(screen.getByRole('combobox', { name: 'Suche im Büroarchiv' }), 'holzel');
  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/?q=holzel'));
  expect(screen.queryByRole('listbox')).toBeNull(); // the results are the suggestions here
});

test('a lone * searches as you type too: it is one character but a whole search (all files)', async () => {
  mockFetch({ '/api/search': RESULT, '/api/search/options': { projects: [], sources: [], years: [] } });
  at('/');
  await userEvent.type(screen.getByRole('combobox', { name: 'Suche im Büroarchiv' }), '*');
  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/?q=*'));
});

test('on other pages typing suggests files, projects, norms and words; arrows and Enter open one', async () => {
  rememberSearch('Holzelementbau UND Brandschutz');
  mockFetch({ '/api/search': RESULT, '/api/search/options': { projects: [], sources: [], years: [] } });
  at('/projekte');
  const field = screen.getByRole('combobox', { name: 'Suche im Büroarchiv' });
  await userEvent.type(field, 'holzel');
  const list = await screen.findByRole('listbox', { name: 'Vorschläge für holzel' });
  expect(list).toHaveTextContent('Holzelementbau UND Brandschutz'); // recent
  expect(screen.getByRole('option', { name: /Baubeschrieb MFH Lindenhof/ })).toBeInTheDocument();
  expect(screen.getByRole('option', { name: /SIA 265/ })).toBeInTheDocument();
  expect(screen.getByText(/alle 24 Treffer/)).toBeInTheDocument();
  await userEvent.keyboard('{Tab}'); // takes the word
  expect(field).toHaveValue('Holzelementbau ');
  await userEvent.clear(field);
  await userEvent.type(field, 'holzel');
  await screen.findByRole('listbox');
  await userEvent.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}'); // recent, word, first file
  expect(field).toHaveAttribute('aria-activedescendant', 'ta-file-d1');
  await userEvent.keyboard('{Enter}');
  expect(screen.getByTestId('where')).toHaveTextContent('/dateien/d1?q=holzel');
});

test('Enter on other pages still opens all results; Esc closes the suggestions', async () => {
  mockFetch({ '/api/search': RESULT, '/api/search/options': { projects: [], sources: [], years: [] } });
  at('/normen');
  const field = screen.getByRole('combobox', { name: 'Suche im Büroarchiv' });
  await userEvent.type(field, 'holzel');
  await screen.findByRole('listbox');
  await userEvent.keyboard('{Escape}');
  expect(screen.queryByRole('listbox')).toBeNull();
  await userEvent.keyboard('{Enter}');
  expect(screen.getByTestId('where')).toHaveTextContent('/?q=holzel');
  expect(recentSearches()).toEqual(['holzel']);
});

test('in a folder the field searches that folder and stays there; emptying it ends the search', async () => {
  mockFetch({});
  at('/dateien/ordner/s1?pfad=A&q=Holz&nur=treffer');
  const field = screen.getByLabelText('Suche in diesem Ordner');
  expect(field).toHaveValue('Holz');
  await userEvent.clear(field);
  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(/^\/dateien\/ordner\/s1\?pfad=A$/));
  expect(field).toHaveValue('');
  await userEvent.type(field, 'Beton{Enter}');
  expect(screen.getByTestId('where')).toHaveTextContent('/dateien/ordner/s1?pfad=A&q=Beton');
});

test('word completions come from the results', () => {
  expect(completions('Fassade holzel', RESULT)).toEqual(['Holzelementbau']);
  expect(completions('h', RESULT)).toEqual([]);
  expect(complete('Fassade holzel', 'Holzelementbau')).toBe('Fassade Holzelementbau ');
});

test('a refined search replaces the newest entry instead of adding one', () => {
  rememberSearch('h');
  rememberSearch('hol');
  rememberSearch('holz');
  rememberSearch('beton');
  rememberSearch('holz');
  expect(recentSearches()).toEqual(['holz', 'beton']);
});

test('the empty field shows the last searches, and picking one searches for it', async () => {
  mockFetch({ '/api/search': RESULT, '/api/search/options': { projects: [], sources: [], years: [] } });
  rememberSearch('Brandschutz');
  rememberSearch('holzel');
  at('/normen');
  const field = screen.getByRole('combobox', { name: 'Suche im Büroarchiv' });
  await userEvent.click(field);
  const list = await screen.findByRole('listbox', { name: 'Zuletzt gesucht' });
  expect(within(list).getAllByRole('option').map((o) => o.textContent)).toEqual(['↺holzel', '↺Brandschutz']);
  await userEvent.keyboard('{ArrowDown}{ArrowDown}{Enter}');
  expect(screen.getByTestId('where')).toHaveTextContent('/?q=Brandschutz');
});

test('typing on the search page counts as a search', async () => {
  mockFetch({ '/api/search': RESULT, '/api/search/options': { projects: [], sources: [], years: [] } });
  at('/');
  await userEvent.type(screen.getByRole('combobox', { name: 'Suche im Büroarchiv' }), 'holzel');
  await waitFor(() => expect(recentSearches()).toEqual(['holzel']));
});
