/** The sections in the rail. Add a section here and a route in App.tsx. */
import { IconBell, IconBook2, IconBookmark, IconFolder, IconSearch, IconSettings } from '@tabler/icons-react';
import type { ReactNode } from 'react';

export interface Section {
  label: string;
  /** The page title in the top bar. */
  title: string;
  href: string;
  icon: ReactNode;
  adminOnly?: boolean;
  /** Shown at the bottom of the rail. */
  bottom?: boolean;
}

const icon = { size: 20, stroke: 1.6 };

export const SECTIONS: Section[] = [
  { label: 'Suche', title: 'Suche im Büroarchiv', href: '/', icon: <IconSearch {...icon} /> },
  { label: 'Merkliste', title: 'Gespeicherte Suchen', href: '/gespeichert', icon: <IconBookmark {...icon} /> },
  { label: 'Projekte', title: 'Projekte', href: '/projekte', icon: <IconFolder {...icon} /> },
  { label: 'Normen', title: 'Normenregister', href: '/normen', icon: <IconBook2 {...icon} /> },
  { label: 'Meldungen', title: 'Meldungen', href: '/meldungen', icon: <IconBell {...icon} /> },
  { label: 'System', title: 'System', href: '/admin', icon: <IconSettings {...icon} />, adminOnly: true, bottom: true },
];

/** The section a path belongs to: "/projekte/12" -> Projekte. */
export function sectionFor(pathname: string): Section {
  return SECTIONS.find((s) => s.href !== '/' && (pathname === s.href || pathname.startsWith(s.href + '/'))) ?? SECTIONS[0];
}
