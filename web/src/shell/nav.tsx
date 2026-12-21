/** The sections in the rail. Add a section here and a route in App.tsx. */
import { IconBell, IconBookmark, IconFileText, IconFolder, IconSearch, IconSettings } from '@tabler/icons-react';
import type { ReactNode } from 'react';

export interface Section {
  label: string;
  /** The page title in the top bar. */
  title: string;
  href: string;
  icon: ReactNode;
  adminOnly?: boolean;
  /** Other paths that belong to this section (old addresses, detail pages elsewhere). */
  also?: string[];
  /** Shown at the bottom of the rail. */
  bottom?: boolean;
}

const icon = { size: 20, stroke: 1.6 };

export const SECTIONS: Section[] = [
  { label: 'Suche', title: 'Suche im Büroarchiv', href: '/', icon: <IconSearch {...icon} /> },
  { label: 'Merkliste', title: 'Gespeicherte Suchen', href: '/gespeichert', icon: <IconBookmark {...icon} /> },
  { label: 'Projekte', title: 'Projekte', href: '/projekte', icon: <IconFolder {...icon} /> },
  { label: 'Grundlagen', title: 'Grundlagen', href: '/grundlagen', icon: <IconFileText {...icon} />, also: ['/normen'] },
  { label: 'Meldungen', title: 'Meldungen', href: '/meldungen', icon: <IconBell {...icon} /> },
  { label: 'System', title: 'System', href: '/admin', icon: <IconSettings {...icon} />, adminOnly: true, bottom: true },
];

const under = (pathname: string, base: string) => pathname === base || pathname.startsWith(base + '/');

/** The section a path belongs to: "/projekte/12" -> Projekte, "/normen/7" -> Grundlagen. */
export function sectionFor(pathname: string): Section {
  return SECTIONS.find((s) => s.href !== '/' && [s.href, ...(s.also ?? [])].some((b) => under(pathname, b))) ?? SECTIONS[0];
}
