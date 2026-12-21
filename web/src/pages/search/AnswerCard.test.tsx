import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import type { SearchResult } from '../../api';
import { mockFetch, renderAt } from '../../test/render';
import { markedParts, type Answer, type AnswerSource } from './ai';
import { SearchPage } from './SearchPage';

const QUESTION = 'Welcher Abbrand gilt nach TEST 901?';
const result = (over: Partial<SearchResult> = {}): SearchResult => ({
  query: QUESTION, documents: 0, pages: 0, took_ms: 3, error: null, hits: [], norms: [], scope: null, offset: 0, limit: 20,
  question: true, question_words: ['Abbrand', 'TEST 901'], ai: true, ...over,
});
const NORM: AnswerSource = {
  n: 1, kind: 'norm', id: 'n1', title: 'TEST 901', label: 'TEST 901:2026 · S. 5', page: 'S. 5', ext: 'pdf', edition: '2026',
  status: 'gültig', date: null, project: null, document_id: 'd9', page_no: 5, path: 'Normen/TEST_901.pdf', source_id: 's1', link: null,
  text: 'Es gilt ein Abbrand von 0.7 mm pro Minute. Mehr nicht.', marks: [[12, 41]],
};
const FILE: AnswerSource = {
  ...NORM, n: 2, kind: 'file', id: 'd1', title: 'Konzept', label: 'Konzept, 15.03.2025 · S. 1', page: 'S. 1', edition: null, status: null,
  date: '15.03.2025', project: '2503 MFH Obstgarten', document_id: 'd1', page_no: 1, text: 'TEST 901 Kapitel 5', marks: [[0, 8]],
};
const ANSWER: Answer = {
  question: QUESTION, words: ['Abbrand', 'TEST 901'], found: true, dropped: 0, more: false, provider: 'Infomaniak', place: 'Schweiz', nearest: [],
  claims: [{ text: 'Es sind **0.7 mm** pro Minute.', sources: [1] }, { text: 'Das Konzept stützt sich darauf.', sources: [2] }],
  not_found: ['Welche Ausgabe das Konzept meint.'], sources: [NORM, FILE],
  unread: [{ id: 'n2', code: 'SIA 265', title: 'Holzbau', edition: '2021', publisher: 'SIA', viewer_url: 'https://example.org/v', has_text: false }],
  sent: [{ label: NORM.label, text: NORM.text }, { label: FILE.label, text: FILE.text }],
};

const show = (q = QUESTION) => renderAt(<Routes><Route path="/" element={<SearchPage />} /></Routes>, `/?q=${encodeURIComponent(q)}`);
const asks = (calls: { url: URL }[]) => calls.filter((c) => c.url.pathname === '/api/ai/answer');
afterEach(() => vi.unstubAllGlobals());

describe('KI-Antwort', () => {
  it('answers a question with sources, what is missing and norms it did not read', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER });
    show();
    const card = await screen.findByRole('region', { name: 'Antwort der KI' });
    expect(await within(card).findByText('0.7 mm')).toBeInTheDocument();
    expect(within(card).getByText(/Welche Ausgabe das Konzept meint/)).toBeInTheDocument();
    expect(within(card).getByText('2 Quellen')).toBeInTheDocument();
    expect(within(card).getByText(/nur im Register. Die KI hat den Text nicht gelesen/)).toBeInTheDocument();
    expect(within(card).getByText(/Recherchehilfe, keine Prüfung/)).toBeInTheDocument();
    expect(screen.getByText(/aus deiner Frage/)).toHaveTextContent('für die Wörter Abbrand und TEST 901 aus deiner Frage');
    expect(asks(calls)).toHaveLength(1);
    expect(JSON.parse(String((asks(calls)[0] as { init?: RequestInit }).init?.body)).q).toBe(QUESTION);
  });

  it('shows the quoted words of a source and steps through the sources', async () => {
    mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER });
    show();
    await userEvent.click(await screen.findByRole('button', { name: `Quelle 1: ${NORM.label}` }));
    const panel = screen.getByRole('region', { name: 'Quelle 1' });
    expect(within(panel).getByText('Abbrand von 0.7 mm pro Minute').tagName).toBe('MARK');
    expect(within(panel).getByRole('link', { name: 'Datei auf Seite 5 öffnen' })).toHaveAttribute('href', expect.stringContaining('/dateien/d9?'));
    await userEvent.click(within(panel).getByRole('button', { name: 'Weiter' }));
    expect(screen.getByRole('region', { name: 'Quelle 2' })).toHaveTextContent('2503 MFH Obstgarten');
  });

  it('shows what was sent, and hides on request', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER });
    show();
    const card = await screen.findByRole('region', { name: 'Antwort der KI' });
    await within(card).findByText('0.7 mm');
    await userEvent.click(within(within(card).getByText(/Infomaniak, Schweiz. Gesendet: deine Frage und 2 Textstellen/)).getByRole('button', { name: 'Ansehen' }));
    expect(await screen.findByText('An die KI gesendet')).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    await userEvent.click(within(card).getByRole('button', { name: 'Ausblenden' }));
    expect(screen.queryByRole('region', { name: 'Antwort der KI' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'KI-Antwort zeigen' }));
    expect(await screen.findByText('0.7 mm')).toBeInTheDocument();
    expect(asks(calls)).toHaveLength(1);
  });

  it('says "Nicht gefunden" with the closest passage', async () => {
    mockFetch({ '/api/search': result(), '/api/ai/answer': { ...ANSWER, found: false, claims: [], sources: [], nearest: [{ ...FILE, n: 1, marks: [] }], unread: [] } });
    show();
    expect(await screen.findByText('Nicht gefunden.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: `Quelle 1: ${FILE.label}` }));
    expect(screen.getByRole('region', { name: 'Quelle 1' })).toBeInTheDocument();
  });

  it('asks nothing for plain words or an unfinished question until the button is pressed', async () => {
    for (const [q, question] of [['Brandschutz Holzbau', false], ['Welcher Abbrand gilt', true]] as const) {
      const calls = mockFetch({ '/api/search': result({ query: q, question, question_words: [] }), '/api/ai/answer': ANSWER });
      const { unmount } = show(q);
      const button = await screen.findByRole('button', { name: 'Mit KI beantworten' });
      expect(asks(calls)).toHaveLength(0);
      await userEvent.click(button);
      expect(await screen.findByText('0.7 mm')).toBeInTheDocument();
      unmount();
    }
  });

  it('never asks when the office has no AI', async () => {
    const calls = mockFetch({ '/api/search': result({ ai: false }), '/api/ai/answer': ANSWER });
    show();
    await screen.findByText(/aus deiner Frage/);
    expect(screen.queryByRole('button', { name: 'Mit KI beantworten' })).not.toBeInTheDocument();
    expect(asks(calls)).toHaveLength(0);
  });

  it('shows the error and tries again', async () => {
    let fail = true;
    mockFetch({
      '/api/search': result(),
      '/api/ai/answer': () => (fail ? new Response(JSON.stringify({ detail: 'Infomaniak ist nicht erreichbar.' }), { status: 502 }) : ANSWER),
    });
    show();
    expect(await screen.findByText(/Infomaniak ist nicht erreichbar/)).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: 'Nochmals versuchen' }));
    await waitFor(() => expect(screen.getByText('0.7 mm')).toBeInTheDocument());
  });
});

it('cuts text at the marks, counting an emoji as one character', () => {
  expect(markedParts('🏠 Holz und Beton', [[2, 6], [4, 6], [11, 16]])).toEqual([
    { text: '🏠 ', hit: false }, { text: 'Holz', hit: true }, { text: ' und ', hit: false }, { text: 'Beton', hit: true },
  ]);
});
