/**
 * Test helpers for the norm and alert pages: a fake server (fetch answered from a table of routes) and a render
 * with the same providers as the app. Only used by *.test.tsx files.
 */
import { BnbProvider } from '@bitsandbricks/ui';
import { MantineProvider } from '@mantine/core';
import { render } from '@testing-library/react';
import type { ReactElement, ReactNode } from 'react';
import { Link, MemoryRouter, Route, Routes, useSearchParams } from 'react-router-dom';
import { vi } from 'vitest';
import { AuthProvider, useAuth } from '../../auth';
import { theme } from '../../theme';

export interface Call {
  method: string;
  url: string;
  body: unknown;
}

type Handler = (call: Call) => unknown;

/**
 * `fakeServer({'GET /api/norms': [...], 'POST /api/norms': (c) => ({...})})`. Keys are "METHOD path" without the
 * query string. A handler may return a value (answered as JSON) or a Response. Unknown routes answer 404.
 */
export function fakeServer(routes: Record<string, unknown | Handler>, role: 'admin' | 'member' = 'admin') {
  const calls: Call[] = [];
  const me = { id: 'u1', email: 'lea@buero.test', name: 'Lea Muster', role, nas_groups: [], office: 'ARDE' };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body;
    const call = { method, url, body };
    calls.push(call);
    const key = `${method} ${url.split('?')[0]}`;
    if (key === 'GET /api/auth/me') return Response.json(me);
    if (!(key in routes)) return Response.json({ detail: 'Nicht gefunden.' }, { status: 404 });
    const r = routes[key];
    const value = typeof r === 'function' ? (r as Handler)(call) : r;
    if (value instanceof Response) return value;
    if (value === undefined) return new Response(null, { status: 204 });
    return Response.json(value);
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

/** Render `element` at `path`, inside BnbProvider, Mantine, a router and a signed-in AuthProvider. Why Mantine sits
 * inside and has env="test": src/test/render.tsx. */
export function renderAt(path: string, routePattern: string, element: ReactElement) {
  return render(
    <BnbProvider theme={theme} locale="de" link={Link} useSearchParams={useSearchParams}>
      <MantineProvider theme={theme} env="test">
        <MemoryRouter initialEntries={[path]}>
          <AuthProvider>
            <SignedIn>
              <Routes>
                <Route path={routePattern} element={element} />
                <Route path="*" element={<div>andere Seite</div>} />
              </Routes>
            </SignedIn>
          </AuthProvider>
        </MemoryRouter>
      </MantineProvider>
    </BnbProvider>,
  );
}

/** Like the app: pages inside the shell render only once someone is signed in. */
function SignedIn({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user ? <>{children}</> : null;
}

export const SAMPLE_NORM = {
  id: 'n1',
  code: 'SIA 358',
  edition: '2010',
  title: 'Geländer und Brüstungen',
  publisher: 'SIA',
  status: 'gültig',
  valid_from: '2010-01-01',
  replaced_by_id: null,
  topics: ['Absturzsicherung'],
  keywords: ['Geländer'],
  sections: [{ ziffer: '3.1', titel: 'Höhe', notiz: 'Büro: bei Kita immer prüfen' }],
  viewer_url: 'https://shop.sia.ch/viewer/358',
  office_note: null,
  verified: false,
  updated: '2026-12-01T10:00:00Z',
  pack: 'bau_ch',
  text: 'register' as const,
  full_text_url: null,
  file_path: null,
  deadline: null,
  paid: true,
  text_indexed: false,
  licence_note: null,
  text_status: null,
  text_error: null,
  text_pages: 0,
  text_loaded_at: null,
  upload_name: null,
  projects: 2,
};
