/**
 * ⌘K (Ctrl+K on Windows) or "/": jump to a section, or straight to a file. Built on the shared
 * CommandPalette from @bitsandbricks/ui, the same as in Vigildex.
 */
import { CommandPalette, createCommandPalette, type PaletteGroup } from '@bitsandbricks/ui/spotlight';
import { useHotkeys } from '@mantine/hooks';
import { useNavigate } from 'react-router-dom';
import { search } from '../api';
import { isAdmin, useMe } from '../auth';
import { SECTIONS } from './nav';

const [store, palette] = createCommandPalette();

export const openCommandMenu = () => palette.open();

export function CommandMenu() {
  const me = useMe();
  const navigate = useNavigate();
  // ⌘K works even while typing in a field (the search field has focus on most pages); "/" only outside fields.
  useHotkeys([['mod+K', openCommandMenu]], []);
  useHotkeys([['/', openCommandMenu]]);

  const groups: PaletteGroup[] = [
    {
      id: 'pages',
      label: 'Bereiche',
      items: SECTIONS.filter((s) => !s.adminOnly || isAdmin(me)).map((s) => ({ id: s.href, label: s.title, href: s.href })),
    },
  ];

  // Files matching what is typed, plus "search everywhere" as the first item.
  const searchFiles = async (q: string, signal: AbortSignal): Promise<PaletteGroup[]> => {
    const all = { id: 'search-all', label: `Im Archiv suchen: ${q}`, href: `/?q=${encodeURIComponent(q)}` };
    try {
      // A single word is searched as a prefix, so "Gelän" already finds "Geländer".
      const r = await search({ q: /^[\p{L}\p{N}]+$/u.test(q) ? `${q}*` : q, limit: 6 }, signal);
      const files = r.hits.map((h) => ({
        id: h.id,
        label: h.title || h.name,
        description: h.path,
        href: `/?q=${encodeURIComponent(q)}&doc=${encodeURIComponent(h.id)}`,
      }));
      return [{ id: 'files', label: 'Dateien', items: [all, ...files] }];
    } catch {
      return [{ id: 'files', label: 'Dateien', items: [all] }];
    }
  };

  return (
    <CommandPalette
      store={store}
      groups={groups}
      search={searchFiles}
      shortcut={null}
      minQuery={2}
      onNavigate={(href) => navigate(href)}
      placeholder="Projekt, Norm oder Stichwort"
    />
  );
}
