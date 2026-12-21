/**
 * Results per "Art" kind in the current answer, for the Art menu in the search bar. The search page sets them after
 * each search; the search bar (in the shell) reads them. A tiny store, so the two need no shared parent state.
 */
import { useSyncExternalStore } from 'react';
import type { SearchResult } from '../../api';
import { artOf } from './filters';

let counts: Record<string, number> | null = null;
const listeners = new Set<() => void>();

/** Art kind -> count, from an answer of /api/search (null: no search). */
export function artCounts(r: Pick<SearchResult, 'ext_counts' | 'norms' | 'projects'> | null): Record<string, number> | null {
  if (!r) return null;
  const out: Record<string, number> = { dateien: 0, normen: r.norms.length, '3d': 0, bilder: 0, projekte: r.projects?.length ?? 0, plaene: 0 };
  for (const [ext, n] of Object.entries(r.ext_counts ?? {})) out[artOf(ext)] += n;
  return out;
}

export function setArtCounts(next: Record<string, number> | null) {
  counts = next;
  listeners.forEach((l) => l());
}

export function useArtCounts(): Record<string, number> | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => counts,
  );
}
