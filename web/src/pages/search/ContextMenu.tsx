/**
 * A small right-click menu (spec board "Klick", Idee 6). It opens at the mouse, or under the focused row with
 * Shift+F10 or the menu key. ↑ ↓ move, Enter runs, Esc or a click elsewhere closes, and focus goes back to the row.
 *
 * Plain React instead of a library: Mantine has no context menu, and this is all we need.
 */
import { useEffect, useRef, type ReactNode } from 'react';

export type MenuEntry =
  | { label: string; icon?: ReactNode; keys?: string; onSelect: () => void }
  | 'divider';

export function ContextMenu({ x, y, label, entries, onClose }: {
  x: number;
  y: number;
  /** Read out by screen readers, e.g. "Aktionen für Baubeschrieb.pdf". */
  label: string;
  entries: MenuEntry[];
  onClose: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    box.current?.querySelector<HTMLButtonElement>('[role=menuitem]')?.focus();
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) onClose();
    };
    const close = () => onClose();
    document.addEventListener('mousedown', away);
    window.addEventListener('scroll', close, true);
    window.addEventListener('resize', close);
    return () => {
      document.removeEventListener('mousedown', away);
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close);
    };
  }, [onClose]);

  function onKeyDown(e: React.KeyboardEvent) {
    const items = [...(box.current?.querySelectorAll<HTMLButtonElement>('[role=menuitem]') ?? [])];
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      items[(at + step + items.length) % items.length]?.focus();
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      items[e.key === 'Home' ? 0 : items.length - 1]?.focus();
    } else if (e.key === 'Escape' || e.key === 'Tab') {
      e.preventDefault();
      e.stopPropagation();
      onClose();
    }
  }

  // Keep the menu inside the window.
  const left = Math.max(8, Math.min(x, window.innerWidth - 316));
  const top = Math.max(8, Math.min(y, window.innerHeight - 32 * entries.length - 16));

  return (
    <div ref={box} className="context-menu" role="menu" aria-label={label} style={{ left, top }} onKeyDown={onKeyDown}
      onContextMenu={(e) => e.preventDefault()}>
      {entries.map((entry, i) =>
        entry === 'divider' ? (
          <div key={i} className="context-menu-divider" role="separator" />
        ) : (
          <button key={entry.label} type="button" role="menuitem" className="context-menu-item"
            onClick={() => {
              onClose();
              entry.onSelect();
            }}>
            <span className="context-menu-icon" aria-hidden>{entry.icon}</span>
            <span className="context-menu-label">{entry.label}</span>
            {entry.keys && <kbd className="context-menu-keys">{entry.keys}</kbd>}
          </button>
        ),
      )}
    </div>
  );
}
