import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from '../../auth';
import { mockFetch, renderAt } from '../../test/render';
import type { Answer } from '../search/ai';
import { when, type ChatDetail } from './api';
import { ChatPage } from './ChatPage';

const ME = { id: 'u1', email: 'lea@example.ch', name: 'Lea Muster', role: 'member', nas_groups: ['projekte'], office: 'Muster AG', ai: true };
const ANSWER: Answer = {
  question: 'Welcher Abbrand gilt?', words: ['Abbrand'], found: true, dropped: 0, more: false, provider: 'Infomaniak', place: 'Schweiz',
  summary: [{ text: 'Es sind **0.7 mm** pro Minute.', cells: [], sources: [1] }], sections: [], not_found: [], suggestions: [], unread: [], sent: [], sent_talk: 0,
  sources: [{ n: 1, kind: 'file', id: 'd1', ref: 1, title: 'Konzept', label: 'Konzept, 15.03.2025 · S. 1', page: 'S. 1', ext: 'pdf', edition: null,
    status: null, date: '15.03.2025', project: null, document_id: 'd1', page_no: 1, path: 'a/Konzept.pdf', source_id: 's1', link: null, text: 'Abbrand 0.7 mm', marks: [[0, 14]] }],
};
const PROJECT = { id: 'p1', number: '2503', name: 'MFH Obstgarten', status: 'aktiv' };
const CHAT: ChatDetail = { id: 'c1', title: 'Abbrand', questions: 2, updated: '2026-12-02T09:00:00Z', project: PROJECT, shared: true, ai: true, answers: [
  { id: 'a1', question: 'Welcher Abbrand gilt?', created: '2026-12-02T09:00:00Z', answer: ANSWER },
  { id: 'a2', question: 'Was steht im Vertrag?', created: '2026-12-02T09:01:00Z', answer: null },
] };

function Page() {
  const loc = useLocation();
  return useAuth().user ? <><ChatPage /><output data-testid="where">{loc.pathname}</output></> : null;
}
const show = (url: string) => renderAt(<AuthProvider><Routes><Route path="/chat/:id?" element={<Page />} /></Routes></AuthProvider>, url);
const routes = (over = {}) => mockFetch({
  '/api/auth/me': ME, '/api/search/options': { projects: [PROJECT], sources: [], years: [] }, '/api/chats/c1': CHAT, '/api/ai/answer': ANSWER,
  '/api/chats': (_: URL, init?: RequestInit) => (init?.method === 'POST' ? CHAT : [CHAT, { ...CHAT, id: 'c2', title: 'Schneelast', project: null }]), ...over,
});
const sent = (calls: { url: URL; init?: RequestInit }[], path: string, method: string) =>
  calls.filter((c) => c.url.pathname === path && c.init?.method === method).map((c) => JSON.parse(String(c.init?.body ?? 'null')));
afterEach(() => vi.unstubAllGlobals());

describe('chat page', () => {
  it('lists the chats by project and hides an answer whose sources may not be opened', async () => {
    routes();
    show('/chat/c1');
    const list = within(await screen.findByRole('complementary', { name: 'Deine Chats' }));
    expect(within(await list.findByRole('region', { name: '2503 MFH Obstgarten' })).getByText('Abbrand')).toBeInTheDocument();
    expect(within(list.getByRole('region', { name: 'Ohne Projekt' })).getByText('Schneelast')).toBeInTheDocument();
    expect(await screen.findByText('0.7 mm')).toBeInTheDocument();
    const gone = within(screen.getByRole('article', { name: 'Antwort auf: Was steht im Vertrag?' }));
    expect(gone.getByText(/ausgeblendet/)).toBeInTheDocument();
    expect(gone.queryByRole('button', { name: 'Kopieren' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: /^Quelle 1/ }));
    expect(screen.getByRole('region', { name: 'Quelle 1' })).toHaveTextContent('Abbrand 0.7 mm');
    await userEvent.type(list.getByRole('searchbox'), 'schnee');
    expect(list.queryByText('Abbrand')).toBeNull();
  });

  it('starts a chat in a project with the first question', async () => {
    const calls = routes();
    show('/chat?projekt=p1');
    expect(await screen.findByText(/Sucht in Projekt 2503/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('switch', { name: 'Antworten im Büro auffindbar' }));
    await userEvent.type(screen.getByRole('textbox', { name: 'Frage stellen' }), 'Welcher Abbrand gilt?{Enter}');
    expect(await screen.findByText('0.7 mm')).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/chat/c1');
    expect(sent(calls, '/api/chats', 'POST')).toEqual([{ title: 'Welcher Abbrand gilt?', projekt: 'p1', shared: false }]);
    expect(sent(calls, '/api/ai/answer', 'POST')[0]).toMatchObject({ q: 'Welcher Abbrand gilt?', chat: 'c1' });
  });

  it('asks an answer again in its place, and offers another try when that fails', async () => {
    const calls = routes({ '/api/ai/answer': () => new Response('{"detail":"Der Anbieter antwortet nicht."}', { status: 502 }) });
    show('/chat/c1');
    const old = within(await screen.findByRole('article', { name: 'Antwort auf: Welcher Abbrand gilt?' }));
    await userEvent.click(old.getByRole('button', { name: 'Neu beantworten' }));
    expect(await screen.findByText(/Der Anbieter antwortet nicht/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Nochmals versuchen' }));
    expect(sent(calls, '/api/ai/answer', 'POST').map((b) => b.statt)).toEqual(['a1', 'a1']);
  });

  it('deletes an answer only after asking', async () => {
    const calls = routes({ '/api/chats/answers/a1': new Response(null, { status: 204 }) });
    show('/chat/c1');
    const old = within(await screen.findByRole('article', { name: 'Antwort auf: Welcher Abbrand gilt?' }));
    await userEvent.click(old.getByRole('button', { name: 'Antwort löschen' }));
    const deletes = () => calls.filter((c) => c.init?.method === 'DELETE').length;
    const dialog = within(await screen.findByRole('dialog'));
    expect(deletes()).toBe(0);
    await userEvent.click(dialog.getByRole('button', { name: 'Löschen' }));
    expect(deletes()).toBe(1);
  });

  it('can be read but not asked while AI answers are off', async () => {
    routes({ '/api/auth/me': { ...ME, ai: false }, '/api/chats/c1': { ...CHAT, ai: false } });
    show('/chat/c1');
    expect(await screen.findByText('0.7 mm')).toBeInTheDocument();
    expect(screen.queryByRole('textbox', { name: 'Frage stellen' })).toBeNull();
  });
});

it('writes the time for today, the date for other days', () => {
  const now = new Date(2026, 11, 21, 15, 0);
  expect(when(new Date(2026, 11, 21, 9, 14).toISOString(), now)).toBe('Heute, 09:14');
  expect(when(new Date(2026, 11, 18, 9, 14).toISOString(), now)).toBe('18.12.2026');
});
