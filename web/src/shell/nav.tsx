/**
 * The sections in the rail. Add a section here and a route in App.tsx.
 *
 * There are two sets: the office (DOSSRA_MODE=buero, the default) and home (DOSSRA_MODE=privat, Idee 18), where
 * Start is the home page and the search moves to /suche. docs/privat.md.
 */
import {
  IconBell, IconBookmark, IconCalendarEvent, IconFileText, IconFolder, IconFolders, IconHome, IconMessage2, IconPhoto, IconReceipt,
  IconSearch, IconSettings, IconTags,
} from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { useOptionalUser } from '../auth';
import type { AreaKey, Features } from '../features';

export type Mode = 'buero' | 'privat';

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
  /** Hidden when this area is switched off under System › Funktionen. */
  area?: AreaKey;
  /** Hidden while AI answers are off (System › KI-Antworten). */
  ai?: boolean;
  /** Not in the rail, only a title in the top bar (the setup step). */
  hidden?: boolean;
}

const icon = { size: 20, stroke: 1.6 };
const SYSTEM: Section = { label: 'System', title: 'System', href: '/admin', icon: <IconSettings {...icon} />, adminOnly: true, bottom: true };
const CHAT: Section = { label: 'Chat', title: 'Chat', href: '/chat', icon: <IconMessage2 {...icon} />, ai: true };
const TAGS: Section = { label: 'Tags', title: 'Tags', href: '/tags', icon: <IconTags {...icon} /> };
const SETUP: Section = { label: 'Einrichtung', title: 'Einrichtung', href: '/einrichtung', icon: null, adminOnly: true, hidden: true };

export const SECTIONS: Section[] = [
  { label: 'Suche', title: 'Suche im Büroarchiv', href: '/', icon: <IconSearch {...icon} /> },
  CHAT,
  { label: 'Dateien', title: 'Dateien', href: '/dateien', icon: <IconFolders {...icon} /> },
  TAGS,
  { label: 'Merkliste', title: 'Gespeicherte Suchen', href: '/gespeichert', icon: <IconBookmark {...icon} /> },
  { label: 'Projekte', title: 'Projekte', href: '/projekte', icon: <IconFolder {...icon} />, area: 'projects' },
  { label: 'Grundstücke', title: 'Grundstücke', href: '/grundstuecke', icon: <ParcelIcon />, area: 'parcels' },
  { label: 'Grundlagen', title: 'Grundlagen', href: '/grundlagen', icon: <IconFileText {...icon} />, area: 'norms', also: ['/normen'] },
  { label: 'Meldungen', title: 'Meldungen', href: '/meldungen', icon: <IconBell {...icon} />, area: 'norms' },
  SYSTEM,
  SETUP,
];

/** Privat mode: the mock board "Idee 18: Privat-Modus". */
export const PRIVAT_SECTIONS: Section[] = [
  { label: 'Start', title: 'Start', href: '/', icon: <IconHome {...icon} /> },
  { label: 'Suche', title: 'Suche', href: '/suche', icon: <IconSearch {...icon} /> },
  CHAT,
  { label: 'Dateien', title: 'Dateien', href: '/dateien', icon: <IconFolder {...icon} /> },
  TAGS,
  { label: 'Fotos', title: 'Fotos', href: '/fotos', icon: <IconPhoto {...icon} /> },
  { label: 'Steuern', title: 'Steuern', href: '/steuern', icon: <IconReceipt {...icon} /> },
  { label: 'Fristen', title: 'Fristen', href: '/fristen', icon: <IconCalendarEvent {...icon} /> },
  { label: 'Grundlagen', title: 'Grundlagen', href: '/grundlagen', icon: <IconFileText {...icon} /> },
  SYSTEM,
  SETUP,
];

/** The sections with the office's names (Projekte -> Mandanten) and without switched-off areas; at home the
 * privat set. */
export function sectionsFor(features: Features, mode?: Mode): Section[] {
  if (mode === 'privat') return PRIVAT_SECTIONS;
  return SECTIONS.filter((s) => !s.area || features.areas[s.area]).map((s) =>
    s.area === 'projects' ? { ...s, label: features.labels.projects, title: features.labels.projects } : s,
  );
}

const under = (pathname: string, base: string) => pathname === base || pathname.startsWith(base + '/');

/** The section a path belongs to: "/projekte/12" -> Projekte, "/normen/7" -> Grundlagen. */
export function sectionFor(pathname: string, sections: Section[] = SECTIONS): Section {
  return sections.find((s) => s.href !== '/' && [s.href, ...(s.also ?? [])].some((b) => under(pathname, b))) ?? sections[0];
}

/** Where the search page is: "/" in the office, "/suche" at home (Start is "/" there). */
export const searchPathFor = (mode: Mode | undefined): string => (mode === 'privat' ? '/suche' : '/');

/**
 * Which search bar the shell shows on a page: the file search, the parcel search, or none. Only pages where you look
 * for files or norms have one; pages with their own filter (Projekte), forms, detail pages and System get the space
 * instead. A new page has no search bar until it is listed here.
 */
export function searchBarFor(pathname: string, mode?: Mode): 'files' | 'parcels' | null {
  if (pathname === searchPathFor(mode) || pathname === '/') return 'files'; // the search page, and Start at home
  if (pathname === '/dateien' || under(pathname, '/dateien/ordner')) return 'files'; // searches in the open folder
  if (mode === 'privat') return null;
  if (pathname === '/grundlagen') return 'files';
  if (pathname === '/grundstuecke') return 'parcels';
  return null;
}

export function useSearchPath(): string {
  return searchPathFor(useOptionalUser()?.mode);
}

/** Grundstücke: a parcel outline (board "Idee 16"); Tabler has no matching icon. */
function ParcelIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"
      strokeLinejoin="round" aria-hidden>
      <path d="M3 20l5-14 6 3 7-5v16zM8 6l6 3" />
    </svg>
  );
}
