import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import type { SearchResult } from '../../api';
import { mockFetch, renderAt } from '../../test/render';
import { forgetAnswers, markedParts, type Answer, type AnswerSource } from './ai';
import type { OfficeAnswer } from '../chat/api';
import { SearchBar } from '../../shell/SearchBar';
import { SearchPage } from './SearchPage';

const QUESTION = 'Welcher Abbrand gilt nach TEST 901?';
const result = (over: Partial<SearchResult> = {}): SearchResult => ({
  query: QUESTION, documents: 0, pages: 0, took_ms: 3, error: null, hits: [], norms: [], scope: null, offset: 0, limit: 20,
  question: true, question_words: ['Abbrand', 'TEST 901'], ai: true, ...over,
});
const NORM: AnswerSource = {
  n: 1, kind: 'norm', id: 'n1', ref: 5, title: 'TEST 901', label: 'TEST 901:2026 · S. 5', page: 'S. 5', ext: 'pdf', edition: '2026',
  status: 'gültig', date: null, project: null, document_id: 'd9', page_no: 5, path: 'Normen/TEST_901.pdf', source_id: 's1', link: null,
  text: 'Es gilt ein Abbrand von 0.7 mm pro Minute. Mehr nicht.', marks: [[12, 41]],
};
const FILE: AnswerSource = {
  ...NORM, n: 2, kind: 'file', id: 'd1', ref: 1, title: 'Konzept', label: 'Konzept, 15.03.2025 · S. 1', page: 'S. 1', edition: null, status: null,
  date: '15.03.2025', project: '2503 MFH Obstgarten', document_id: 'd1', page_no: 1, text: 'TEST 901 Kapitel 5', marks: [[0, 8]],
};
const ANSWER: Answer = {
  question: QUESTION, words: ['Abbrand', 'TEST 901'], found: true, dropped: 0, more: false, chat_id: 'c1', provider: 'Infomaniak', place: 'Schweiz',
  summary: [{ text: 'Es sind **0.7 mm** pro Minute.', cells: [], sources: [1] }],
  sections: [
    { title: 'Projekte', kind: 'list', columns: [], items: [{ text: '**MFH Obstgarten** stützt sich darauf.', cells: [], sources: [2] }] },
    { title: 'Ausgaben', kind: 'table', columns: ['Ausgabe', 'Abbrand'], items: [{ text: '2026 | 0.7 mm', cells: ['2026', '0.7 mm/min'], sources: [1] }] },
  ],
  suggestions: ['Was gilt für Stützen?'], sent_talk: 0,
  not_found: ['Welche Ausgabe das Konzept meint.'], sources: [NORM, FILE],
  unread: [{ id: 'n2', code: 'SIA 265', title: 'Holzbau', edition: '2021', publisher: 'SIA', viewer_url: 'https://example.org/v', has_text: false }],
  sent: [{ label: NORM.label, text: NORM.text }, { label: FILE.label, text: FILE.text }],
};

const show = (q = QUESTION, more = '') => renderAt(<Routes><Route path="/" element={<><SearchBar /><SearchPage /></>} /></Routes>, `/?q=${encodeURIComponent(q)}${more}`);
const KI = '&tab=ki';
const asks = (calls: { url: URL }[]) => calls.filter((c) => c.url.pathname === '/api/ai/answer');
const bodyOf = (c: unknown) => JSON.parse(String((c as { init?: RequestInit }).init?.body));
const NOTHING: Answer = { ...ANSWER, found: false, summary: [], sections: [], sources: [], suggestions: [], not_found: ['Alles.'], unread: [] };
afterEach(() => {
  vi.unstubAllGlobals();
  forgetAnswers();
});

describe('KI-Antwort', () => {
  it('answers a question with sources, what is missing and norms it did not read', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER });
    show(QUESTION, KI);
    const card = await screen.findByRole('region', { name: 'Antwort der KI' });
    expect(await within(card).findByText('0.7 mm')).toBeInTheDocument();
    expect(within(card).getByText(/Welche Ausgabe das Konzept meint/)).toBeInTheDocument();
    expect(within(card).getByText('2 Quellen')).toBeInTheDocument();
    expect(within(card).getByText(/nur im Register. Die KI hat den Text nicht gelesen/)).toBeInTheDocument();
    expect(within(card).getByText(/Recherchehilfe, keine Prüfung/)).toBeInTheDocument();
    expect(asks(calls)).toHaveLength(1);
    expect(within(card).getByRole('listitem')).toHaveTextContent('MFH Obstgarten stützt sich darauf.');
    expect(within(within(card).getByRole('table')).getByRole('cell', { name: '0.7 mm/min' })).toBeInTheDocument();
    expect(bodyOf(asks(calls)[0]).q).toBe(QUESTION);
  });

  it('shows the quoted words of a source and steps through the sources', async () => {
    mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER });
    show(QUESTION, KI);
    await userEvent.click((await screen.findAllByRole('button', { name: `Quelle 1: ${NORM.label}` }))[0]);
    const panel = screen.getByRole('region', { name: 'Quelle 1' });
    expect(within(panel).getByText('Abbrand von 0.7 mm pro Minute').tagName).toBe('MARK');
    expect(within(panel).getByRole('link', { name: 'Datei auf Seite 5 öffnen' })).toHaveAttribute('href', expect.stringContaining('/dateien/d9?'));
    await userEvent.click(within(panel).getByRole('button', { name: 'Weiter' }));
    expect(screen.getByRole('region', { name: 'Quelle 2' })).toHaveTextContent('2503 MFH Obstgarten');
  });

  it('shows what was sent', async () => {
    mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER });
    show(QUESTION, KI);
    const card = await screen.findByRole('region', { name: 'Antwort der KI' });
    await userEvent.click(within(within(card).getByText(/Infomaniak, Schweiz. Gesendet: deine Frage und 2 Textstellen/)).getByRole('button', { name: 'Ansehen' }));
    expect(await screen.findByText('An die KI gesendet')).toBeInTheDocument();
  });

  it('shows a short form above the results, hides it on request, and opens the rest in its tab', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER });
    show();
    const card = await screen.findByRole('region', { name: 'Antwort der KI' });
    expect(within(card).getByText('0.7 mm')).toBeInTheDocument();
    expect(within(card).queryByRole('table')).not.toBeInTheDocument();
    expect(within(card).getByRole('button', { name: `1 ${NORM.label}` })).toBeInTheDocument(); // document, page and edition
    expect(screen.getByText(/aus deiner Frage/)).toHaveTextContent('für die Wörter Abbrand und TEST 901 aus deiner Frage');
    await userEvent.click(within(card).getByRole('button', { name: 'Ausblenden' }));
    expect(screen.queryByRole('region', { name: 'Antwort der KI' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'KI-Antwort zeigen' }));
    await userEvent.click(screen.getByRole('button', { name: 'Ganze Antwort und weiter fragen' }));
    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByText(/aus deiner Frage/)).not.toBeInTheDocument(); // the results are on the tab Alle
    expect(screen.getByRole('button', { name: 'KI-Antwort' })).toHaveAttribute('aria-current', 'page');
    await userEvent.click(screen.getByRole('button', { name: 'Alle' }));
    expect(await screen.findByText(/aus deiner Frage/)).toBeInTheDocument();
    expect(asks(calls)).toHaveLength(1);
  });

  it('shows no answer at all when nothing was found', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': NOTHING });
    show();
    await waitFor(() => expect(asks(calls)).toHaveLength(1));
    await waitFor(() => expect(screen.queryByText(/KI liest/)).not.toBeInTheDocument());
    expect(screen.queryByRole('region', { name: 'Antwort der KI' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'KI-Antwort' })).not.toBeInTheDocument();
    expect(screen.queryByText(/KI hat dazu nichts/)).not.toBeInTheDocument();
  });

  it('says in one line that nothing was found after the button', async () => {
    mockFetch({ '/api/search': result({ query: 'Schnee', question: false }), '/api/ai/answer': NOTHING });
    show('Schnee');
    await userEvent.click(await screen.findByRole('button', { name: 'Mit KI beantworten' }));
    expect(await screen.findByText('Die KI hat dazu nichts gefunden.')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Antwort der KI' })).not.toBeInTheDocument();
  });

  it('answers follow-up questions with the context, and keeps the talk when coming back', async () => {
    let next: Answer | Response = { ...ANSWER, question: 'Und Stützen?', summary: [{ text: 'Stützen auch.', cells: [], sources: [1] }],
      sections: [], sources: [{ ...FILE, n: 1 }], suggestions: [], sent_talk: 1 };
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': (() => (asks(calls).length > 1 ? next : ANSWER)) as never });
    const { unmount } = show(QUESTION, KI);
    const field = await screen.findByRole('textbox', { name: 'Weitere Frage zu dieser Antwort' });
    await userEvent.type(field, 'Und Stützen?{Enter}');
    expect(await screen.findByText('Stützen auch.')).toBeInTheDocument();
    expect(field).toHaveValue('');
    const body = bodyOf(asks(calls)[1]);
    expect(body.q).toBe('Und Stützen?');
    expect(body.chat).toBe('c1');
    await userEvent.click(screen.getByRole('button', { name: `Quelle 1: ${FILE.label}` }));
    expect(screen.getByRole('region', { name: 'Quelle 1' })).toHaveTextContent('MFH Obstgarten');

    next = NOTHING;
    await userEvent.type(field, 'Und Schnee?{Enter}');
    expect(await screen.findByText(/Dazu steht nichts in den Dateien/)).toBeInTheDocument();
    unmount();
    show(QUESTION, KI);
    expect(await screen.findByText('Stützen auch.')).toBeInTheDocument();
    expect(asks(calls)).toHaveLength(3);
  });

  it('asks a suggested question, and again after an error', async () => {
    let fail = true;
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': (() => (asks(calls).length === 1 ? ANSWER
      : fail ? new Response(JSON.stringify({ detail: 'Zu viele Fragen.' }), { status: 429 }) : { ...ANSWER, summary: [{ text: 'Doch noch.', cells: [], sources: [1] }] })) as never });
    show(QUESTION, KI);
    await userEvent.click(await screen.findByRole('button', { name: 'Was gilt für Stützen?' }));
    expect(await screen.findByText(/Zu viele Fragen/)).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: 'Nochmals versuchen' }));
    expect(await screen.findByText('Doch noch.')).toBeInTheDocument();
    expect(bodyOf(asks(calls)[2]).q).toBe('Was gilt für Stützen?');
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

  it('asks by itself when the KI tab is opened, once, also for plain words', async () => {
    const calls = mockFetch({ '/api/search': result({ query: 'Abbrand', question: false }), '/api/ai/answer': { ...ANSWER, question: 'Abbrand' } });
    show('Abbrand');
    await userEvent.click(await screen.findByRole('button', { name: 'KI-Antwort' }));
    expect(await screen.findByRole('region', { name: 'Antwort der KI' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Alle' }));
    await userEvent.click(screen.getByRole('button', { name: 'KI-Antwort' }));
    expect(asks(calls)).toHaveLength(1);
  });

  it('while typing on the KI tab, asks only once the text has rested', async () => {
    const calls = mockFetch({
      '/api/search': (url: URL) => result({ query: url.searchParams.get('q') ?? '', question: false }), '/api/ai/answer': ANSWER,
    });
    show('Abbrand', KI);
    await waitFor(() => expect(asks(calls)).toHaveLength(1));
    await userEvent.type(screen.getByLabelText('Suche im Büroarchiv'), ' Holz');
    await waitFor(() => expect(calls.some((c) => c.url.pathname === '/api/search' && c.url.searchParams.get('q') === 'Abbrand Holz')).toBe(true));
    expect(asks(calls)).toHaveLength(1);
    await waitFor(() => expect(asks(calls)).toHaveLength(2), { timeout: 4000 });
    expect(bodyOf(asks(calls)[1]).q).toBe('Abbrand Holz');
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

describe('saved answers', () => {
  const SAVED: OfficeAnswer = { id: 'a1', question: QUESTION, created: '2026-12-16T09:00:00Z', answer: ANSWER, chat_id: null, doubted: false,
    project: { id: 'p1', number: '2503', name: 'MFH Obstgarten' } };

  it('shows an answered question instead of asking the AI again', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER, '/api/answers': [SAVED, { ...SAVED, id: 'a2', question: 'Abbrand?' }] });
    show();
    const card = within(await screen.findByRole('region', { name: `Schon beantwortet: ${QUESTION}` }));
    expect(card.getByText('Quellen unverändert')).toBeInTheDocument();
    expect(card.getByText('16.12.2026 · 2503 MFH Obstgarten')).toBeInTheDocument();
    expect(card.queryByRole('table')).toBeNull(); // the short answer only
    expect(asks(calls)).toHaveLength(0);
    await userEvent.click(card.getByRole('button', { name: /^Quelle 1/ }));
    expect(screen.getByRole('region', { name: 'Quelle 1' })).toHaveTextContent('0.7 mm pro Minute');
    await userEvent.click(card.getByRole('button', { name: '1 weitere Antwort' }));
    expect(screen.getAllByRole('region', { name: /^Schon beantwortet/ })).toHaveLength(2);
    expect(screen.getAllByRole('table')).toHaveLength(2);
    expect(asks(calls)).toHaveLength(0);
  });

  it('corrects an answer with a page that says so, and shows its history', async () => {
    let item: OfficeAnswer = SAVED;
    const page = { ...FILE, n: 1, label: 'Detailplan, 14.11.2026 · S. 1', text: 'Abbrand\nneu 0.8 mm', marks: [] };
    const calls = mockFetch({
      '/api/search': result(), '/api/answers': (() => [item]) as never, '/api/answers/seiten': [page],
      '/api/answers/a1/korrektur': (() => {
        item = { ...SAVED, created: '2026-12-22T09:00:00Z', answer: { ...ANSWER, corrected: true, sections: [], summary: [{ text: 'Es sind 0.8 mm.', cells: [], sources: [1] }], sources: [page] } };
        return null;
      }) as never,
      '/api/answers/a1/verlauf': [{ id: null, created: '2026-12-22T09:00:00Z', corrected: true, text: 'Es sind 0.8 mm.', sources: [page.label] },
        { id: 'v1', created: '2026-12-16T09:00:00Z', corrected: false, text: 'Es sind **0.7 mm**.', sources: [NORM.label] }],
      '/api/answers/a1/verlauf/v1': null,
    });
    show();
    await userEvent.click(await screen.findByRole('button', { name: 'Korrigieren' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Antwort korrigieren' }));
    expect(dialog.getByText(/steht auf dieser Seite/)).toBeInTheDocument(); // the quote of the answer
    await userEvent.click(dialog.getByRole('button', { name: 'Andere Seite wählen' }));
    await userEvent.click(await dialog.findByRole('button', { name: /Detailplan/ }));
    const right = dialog.getByRole('textbox', { name: 'Richtig ist' });
    await userEvent.clear(right);
    await userEvent.type(right, 'Es sind 0.8 mm.');
    expect(dialog.getByRole('button', { name: 'Antwort ersetzen' })).toBeDisabled(); // no place yet
    await userEvent.type(dialog.getByRole('textbox', { name: 'Stelle, wörtlich' }), 'Abbrand neu 0.8 mm');
    expect(dialog.getByText(/steht auf dieser Seite/)).toBeInTheDocument();
    await userEvent.click(dialog.getByRole('button', { name: 'Antwort ersetzen' }));
    expect(await screen.findByText('Korrigiert am 22.12.2026')).toBeInTheDocument();
    const sent = calls.find((c) => c.url.pathname.endsWith('/korrektur'))!;
    expect(bodyOf(sent)).toEqual({ text: 'Es sind 0.8 mm.', quote: 'Abbrand neu 0.8 mm', kind: 'file', id: FILE.id, ref: FILE.ref });
    await userEvent.click(screen.getByRole('button', { name: 'Verlauf' }));
    const history = within(screen.getByRole('region', { name: 'Verlauf' }));
    expect(await history.findByText('Gilt jetzt')).toBeInTheDocument();
    expect(history.getByText(/KI-Antwort: Es sind 0.7 mm\./)).toBeInTheDocument();
    await userEvent.click(history.getByRole('button', { name: 'Wiederherstellen' }));
    await waitFor(() => expect(calls.some((c) => c.url.pathname.endsWith('/verlauf/v1') && c.init?.method === 'POST')).toBe(true));
  });

  it('reports an answer as doubtful, which the AI then answers again', async () => {
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': ANSWER, '/api/answers': [{ ...SAVED, doubted: true }], '/api/answers/a1/fraglich': null });
    show();
    await waitFor(() => expect(asks(calls)).toHaveLength(1));
    await userEvent.click(await screen.findByRole('button', { name: /^Antworten/ }));
    expect(await screen.findByText('Als fraglich gemeldet')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Korrigieren' }));
    await userEvent.click(await screen.findByRole('button', { name: /zurücknehmen/ }));
    await waitFor(() => expect(bodyOf(calls.find((c) => c.url.pathname.endsWith('/fraglich'))!)).toEqual({ doubted: false }));
  });

  it('asks again when a source has changed since', async () => {
    const changed = { ...SAVED, answer: { ...ANSWER, sources: [{ ...NORM, changed: true, marks: [] }, FILE] } };
    const calls = mockFetch({ '/api/search': result(), '/api/ai/answer': { ...ANSWER, earlier: ['2026-12-16T09:00:00Z'] }, '/api/answers': [changed] });
    show();
    expect(await screen.findByText(/Ausgehend von 1 früheren Antwort vom 16.12.2026/)).toBeInTheDocument();
    expect(asks(calls)).toHaveLength(1);
    expect(screen.queryByRole('region', { name: /^Schon beantwortet/ })).toBeNull();
  });
});

it('cuts text at the marks, counting an emoji as one character', () => {
  expect(markedParts('🏠 Holz und Beton', [[2, 6], [4, 6], [11, 16]])).toEqual([
    { text: '🏠 ', hit: false }, { text: 'Holz', hit: true }, { text: ' und ', hit: false }, { text: 'Beton', hit: true },
  ]);
});
