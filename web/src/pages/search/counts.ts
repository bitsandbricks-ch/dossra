/** Results per "Art" kind in the current answer, for the tabs above the results (ResultTabs.tsx). */
import type { SearchResult } from '../../api';
import { artOf } from './filters';

/** Art kind -> count, from an answer of /api/search. */
export function artCounts(r: Pick<SearchResult, 'ext_counts' | 'norms' | 'projects'>): Record<string, number> {
  const out: Record<string, number> = { dateien: 0, normen: r.norms.length, '3d': 0, bilder: 0, projekte: r.projects?.length ?? 0, plaene: 0 };
  for (const [ext, n] of Object.entries(r.ext_counts ?? {})) out[artOf(ext)] += n;
  return out;
}
