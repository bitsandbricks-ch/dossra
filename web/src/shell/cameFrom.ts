/**
 * Where the person came from inside the app, for "back" links that name the page they return to (the file page is
 * opened from search, projects, saved searches, alerts, norms and system pages).
 *
 * The Shell calls trackLocation() on every navigation. Child pages render before that effect runs, so during the
 * first render of a new page `current` is still the page the person came from.
 */
let current: string | null = null;
let previous: string | null = null;

export function trackLocation(path: string): void {
  if (path === current) return;
  previous = current;
  current = path;
}

/** The in-app path (with ?query) the person came from to `here`, or null when they opened `here` directly. */
export function cameFrom(here: string): string | null {
  return current !== null && current !== here ? current : previous;
}

/** For tests. */
export function resetLocations(): void {
  current = previous = null;
}

/** The back link for a page opened from `from`: where it goes and what it says (German, du). */
export function backLink(from: string | null, searchPath = '/'): { to: string; label: string } {
  if (!from) return { to: searchPath, label: 'Zur Suche' };
  const [path, query = ''] = from.split('?');
  const params = new URLSearchParams(query);
  if (path === searchPath) return { to: from, label: params.get('q') ? 'Zurück zu den Treffern' : 'Zurück zur Suche' };
  if (path === '/tags') return { to: from, label: 'Zurück zu den Tags' };
  if (path === '/gespeichert') return { to: from, label: 'Zurück zur Merkliste' };
  if (/^\/projekte\/[^/]+/.test(path)) return { to: from, label: 'Zurück zum Projekt' };
  if (path.startsWith('/projekte')) return { to: from, label: 'Zurück zu den Projekten' };
  if (/^\/normen\/[^/]+/.test(path)) return { to: from, label: 'Zurück zur Norm' };
  if (path.startsWith('/normen')) return { to: from, label: 'Zurück zu den Normen' };
  if (path.startsWith('/meldungen')) return { to: from, label: 'Zurück zu den Meldungen' };
  if (path.startsWith('/admin')) return { to: from, label: 'Zurück zum System' };
  if (path.startsWith('/dateien/ordner/')) return { to: from, label: 'Zurück zum Ordner' };
  if (path.startsWith('/dateien/')) return { to: from, label: 'Zurück zur vorherigen Datei' };
  if (path === '/dateien') return { to: from, label: 'Zurück zu den Dateien' };
  if (path === '/') return { to: from, label: 'Zurück zur Startseite' };
  if (path.startsWith('/grundlagen')) return { to: from, label: 'Zurück zu den Grundlagen' };
  return { to: from, label: 'Zurück' };
}
