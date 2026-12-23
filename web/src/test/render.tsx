/** Renders a page with the providers the app uses, at a given address. */
import { BnbProvider } from '@bitsandbricks/ui';
import { MantineProvider } from '@mantine/core';
import { render } from '@testing-library/react';
import type { ReactNode } from 'react';
import { Link, MemoryRouter, useSearchParams } from 'react-router-dom';
import { theme } from '../theme';

// BnbProvider has a MantineProvider of its own, so env="test" must sit inside it. Without it, menus keep their
// transitions and Mantine sometimes hides them, because every element is 0 x 0 pixels in jsdom.
export function renderAt(ui: ReactNode, url = '/') {
  return render(
    <BnbProvider theme={theme} locale="de" link={Link} useSearchParams={useSearchParams}>
      <MantineProvider theme={theme} forceColorScheme="light" env="test">
        <MemoryRouter initialEntries={[url]}>{ui}</MemoryRouter>
      </MantineProvider>
    </BnbProvider>,
  );
}

/** A fetch stand-in: answers by path ("/api/search") with JSON, 404 for anything else. Records the calls. */
export function mockFetch(routes: Record<string, unknown | ((url: URL, init?: RequestInit) => unknown)>) {
  const calls: { url: URL; init?: RequestInit }[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    calls.push({ url, init });
    const route = routes[url.pathname];
    if (route === undefined) return new Response(JSON.stringify({ detail: 'Nicht gefunden.' }), { status: 404 });
    const body = typeof route === 'function' ? route(url, init) : route;
    if (body instanceof Response) return body;
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fn);
  return calls;
}
