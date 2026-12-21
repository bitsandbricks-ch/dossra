/** Labels and links for saved searches. */
import { withParams } from '../../api';
import type { SavedSearch, Scope } from './api';

export const SCOPE_LABELS: Record<Scope, string> = {
  privat: 'Nur ich',
  gruppe: 'Team',
  projekt: 'Projekt',
  buero: 'Ganzes Büro',
};

/** The order of the groups on the page: own searches first, the whole office last. */
export const SCOPE_ORDER: Scope[] = ['privat', 'gruppe', 'projekt', 'buero'];

/** "Team projekte", "Projekt 2101", "Nur ich", "Ganzes Büro". */
export function scopeText(x: Pick<SavedSearch, 'scope' | 'group_name' | 'project'>): string {
  if (x.scope === 'gruppe') return `Team ${x.group_name ?? ''}`.trim();
  if (x.scope === 'projekt') return `Projekt ${x.project?.number ?? ''}`.trim();
  return SCOPE_LABELS[x.scope];
}

/**
 * The search page with this search filled in: "/?q=Brandschutz&typ=pdf,word&projekt=…".
 * `types` are the search page's filter keys (pages/search/filters.ts), sent as one comma-joined value.
 */
export function searchHref(x: Pick<SavedSearch, 'query' | 'types' | 'project'>): string {
  return withParams('/', { q: x.query, typ: x.types.join(','), projekt: x.project?.id });
}
