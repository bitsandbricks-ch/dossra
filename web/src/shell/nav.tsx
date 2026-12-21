/** The sections in the rail. Add a section here and a route in App.tsx. */
import { IconBell, IconBook2, IconBookmark, IconFolder, IconSearch, IconSettings } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import type { AreaKey, Features } from '../features';

export interface Section {
  label: string;
  /** The page title in the top bar. */
  title: string;
  href: string;
  icon: ReactNode;
  adminOnly?: boolean;
  /** Shown at the bottom of the rail. */
  bottom?: boolean;
  /** Hidden when this area is switched off under System › Funktionen. */
  area?: AreaKey;
  /** Not in the rail, only a title in the top bar (the setup step). */
  hidden?: boolean;
}

const icon = { size: 20, stroke: 1.6 };

export const SECTIONS: Section[] = [
  { label: 'Suche', title: 'Suche im Büroarchiv', href: '/', icon: <IconSearch {...icon} /> },
  { label: 'Merkliste', title: 'Gespeicherte Suchen', href: '/gespeichert', icon: <IconBookmark {...icon} /> },
  { label: 'Projekte', title: 'Projekte', href: '/projekte', icon: <IconFolder {...icon} />, area: 'projects' },
  { label: 'Normen', title: 'Normenregister', href: '/normen', icon: <IconBook2 {...icon} />, area: 'norms' },
  { label: 'Meldungen', title: 'Meldungen', href: '/meldungen', icon: <IconBell {...icon} />, area: 'norms' },
  { label: 'System', title: 'System', href: '/admin', icon: <IconSettings {...icon} />, adminOnly: true, bottom: true },
  { label: 'Einrichtung', title: 'Einrichtung', href: '/einrichtung', icon: null, adminOnly: true, hidden: true },
];

/** The sections with the office's names (Projekte -> Mandanten) and without switched-off areas. */
export function sectionsFor(features: Features): Section[] {
  return SECTIONS.filter((s) => !s.area || features.areas[s.area]).map((s) =>
    s.area === 'projects' ? { ...s, label: features.labels.projects, title: features.labels.projects } : s,
  );
}

/** The section a path belongs to: "/projekte/12" -> Projekte. */
export function sectionFor(pathname: string, sections: Section[] = SECTIONS): Section {
  return sections.find((s) => s.href !== '/' && (pathname === s.href || pathname.startsWith(s.href + '/'))) ?? sections[0];
}
