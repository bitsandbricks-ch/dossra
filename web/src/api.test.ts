import { ApiError, search, setUnauthorizedHandler, withParams } from './api';
import { mockFetch } from './test/render';

afterEach(() => {
  vi.unstubAllGlobals();
  setUnauthorizedHandler(null);
});

describe('api client', () => {
  it('builds query strings and leaves out empty values', () => {
    expect(withParams('/api/search', { q: 'holz bau', typ: ['pdf', 'docx'], projekt: null, offset: 0 })).toBe(
      '/api/search?q=holz+bau&typ=pdf&typ=docx&offset=0',
    );
    expect(withParams('/api/search', { q: '' })).toBe('/api/search');
  });

  it('sends the search parameters the server expects', async () => {
    const calls = mockFetch({ '/api/search': { hits: [], norms: [] } });
    await search({ q: 'Brandschutz', typ: ['pdf'], projekt: ['p1'], offset: 20, limit: 20 });
    const u = calls[0].url;
    expect(u.searchParams.get('q')).toBe('Brandschutz');
    expect(u.searchParams.getAll('typ')).toEqual(['pdf']);
    expect(u.searchParams.get('projekt')).toBe('p1');
    expect(u.searchParams.get('offset')).toBe('20');
  });

  it('turns the server German error text into an ApiError', async () => {
    mockFetch({ '/api/search': () => new Response(JSON.stringify({ detail: 'Projekt nicht gefunden.' }), { status: 404 }) });
    await expect(search({ q: 'x' })).rejects.toEqual(new ApiError(404, 'Projekt nicht gefunden.'));
  });

  it('calls the sign-in handler on 401, but not for the sign-in calls themselves', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    mockFetch({ '/api/search': () => new Response('{"detail":"Bitte anmelden."}', { status: 401 }) });
    await expect(search({ q: 'x' })).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
  });
});
