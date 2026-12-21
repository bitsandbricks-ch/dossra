/**
 * The sections in the rail. Add a section here and a route in App.tsx.
 *
 * There are two sets: the office (DOSSRA_MODE=buero, the default) and home (DOSSRA_MODE=privat, Idee 18), where
 * Start is the home page and the search moves to /suche. docs/privat.md.
 */
import {
  IconBell, IconBook2, IconBookmark, IconCalendarEvent, IconFileText, IconFolder, IconHome, IconPhoto, IconReceipt,
  IconSearch, IconSettings,
} from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { useOptionalUser } from '../auth';

export type Mode = 'buero' | 'privat';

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
const SYSTEM: Section = { label: 'System', title: 'System', href: '/admin', icon: <IconSettings {...icon} />, adminOnly: true, bottom: true };

export const SECTIONS: Section[] = [
  { label: 'Suche', title: 'Suche im Büroarchiv', href: '/', icon: <IconSearch {...icon} /> },
  { label: 'Merkliste', title: 'Gespeicherte Suchen', href: '/gespeichert', icon: <IconBookmark {...icon} /> },
  { label: 'Projekte', title: 'Projekte', href: '/projekte', icon: <IconFolder {...icon} /> },
  { label: 'Normen', title: 'Normenregister', href: '/normen', icon: <IconBook2 {...icon} /> },
  { label: 'Meldungen', title: 'Meldungen', href: '/meldungen', icon: <IconBell {...icon} /> },
  SYSTEM,
];

/** Privat mode: the mock board "Idee 18: Privat-Modus". */
export const PRIVAT_SECTIONS: Section[] = [
  { label: 'Start', title: 'Start', href: '/', icon: <IconHome {...icon} /> },
  { label: 'Suche', title: 'Suche', href: '/suche', icon: <IconSearch {...icon} /> },
  { label: 'Dateien', title: 'Dateien', href: '/dateien', icon: <IconFolder {...icon} /> },
  { label: 'Fotos', title: 'Fotos', href: '/fotos', icon: <IconPhoto {...icon} /> },
  { label: 'Steuern', title: 'Steuern', href: '/steuern', icon: <IconReceipt {...icon} /> },
  { label: 'Fristen', title: 'Fristen', href: '/fristen', icon: <IconCalendarEvent {...icon} /> },
  { label: 'Grundlagen', title: 'Grundlagen', href: '/grundlagen', icon: <IconFileText {...icon} /> },
  SYSTEM,
];

export const sectionsFor = (mode: Mode | undefined): Section[] => (mode === 'privat' ? PRIVAT_SECTIONS : SECTIONS);

/** The section a path belongs to: "/projekte/12" -> Projekte. */
export function sectionFor(pathname: string, mode?: Mode): Section {
  const all = sectionsFor(mode);
  return all.find((s) => s.href !== '/' && (pathname === s.href || pathname.startsWith(s.href + '/'))) ?? all[0];
}

/** Where the search page is: "/" in the office, "/suche" at home (Start is "/" there). */
export const searchPathFor = (mode: Mode | undefined): string => (mode === 'privat' ? '/suche' : '/');

export function useSearchPath(): string {
  return searchPathFor(useOptionalUser()?.mode);
}
