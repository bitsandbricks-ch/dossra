import { screen, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from '../../auth';
import { mockFetch, renderAt } from '../../test/render';
import { ProjectChatsPage } from './ProjectChatsPage';

afterEach(() => vi.unstubAllGlobals());
const Page = () => (useAuth().user ? <ProjectChatsPage /> : null);

it('lists the own chats and the answers of the office about the project', async () => {
  const project = { id: 'p1', number: '2503', name: 'MFH Obstgarten' };
  mockFetch({
    '/api/auth/me': { id: 'u1', email: 'l@example.ch', name: 'Lea', role: 'member', nas_groups: [], office: 'Muster AG', ai: true },
    '/api/projects/p1': { ...project, type_info: { id: 'tech', label: 'Tech', parts: [], writable: true } },
    '/api/chats': [{ id: 'c1', title: 'Abbrand', questions: 3, updated: '2026-12-02T09:00:00Z', project, shared: true }],
    '/api/answers': [{ id: 'a1', question: 'Welche Geländerhöhe gilt?', created: '2026-12-16T09:00:00Z', project, chat_id: null, answer: { sources: [{ changed: false }] } }],
  });
  renderAt(<AuthProvider><Routes><Route path="/projekte/:id/chats" element={<Page />} /></Routes></AuthProvider>, '/projekte/p1/chats');
  const own = within(await screen.findByRole('region', { name: 'Deine Chats' }));
  expect(await own.findByRole('link', { name: /Abbrand.*3 Fragen/ })).toHaveAttribute('href', '/chat/c1');
  expect(own.getByRole('link', { name: 'Neuer Chat zu 2503' })).toHaveAttribute('href', '/chat?projekt=p1');
  const answer = await screen.findByRole('link', { name: /Welche Geländerhöhe gilt\?.*1 Quelle · unverändert/ });
  expect(answer.getAttribute('href')).toContain('tab=antworten');
  expect(screen.getByRole('link', { name: 'Chats' })).toBeInTheDocument();
});
