/**
 * What the last search found, for the filter menus: the search page writes it, the search bar in the shell reads it.
 * null: no search on the page, so the menus offer everything from /api/search/options.
 */
import { useSyncExternalStore } from 'react';
import type { FoundChoices } from '../../api';

let found: FoundChoices | null = null;
const listeners = new Set<() => void>();

export function setFound(next: FoundChoices | null): void {
  found = next;
  listeners.forEach((tell) => tell());
}

export const useFound = (): FoundChoices | null => useSyncExternalStore(
  (tell) => {
    listeners.add(tell);
    return () => listeners.delete(tell);
  },
  () => found,
);
