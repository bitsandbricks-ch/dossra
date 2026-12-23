/**
 * The frame around every page (layout "Variante B", spec board "Tippen"): a full-width header with the 3 px Waldgrün
 * strip, logo, "where you are", NAS status and account; below it the section rail and the content column, which
 * starts with the search bar on the pages that need one (searchBarFor in nav.tsx); the status bar with the index counts at the bottom.
 */
import { Menu } from '@mantine/core';
import { useEffect, type ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { trackLocation } from './cameFrom';
import { isAdmin, useAuth, useMe } from '../auth';
import { LicenceBanner } from '../pages/licence/LicenceBanner';
import { LogoMark, Wordmark } from './Logo';
import { useFeatures } from '../features';
import { searchBarFor, sectionFor, sectionsFor, type Section } from './nav';
import { ParcelSearchBar } from '../pages/parcels/ParcelSearchBar';
import { SearchBar, SearchShortcut } from './SearchBar';
import { StatusBar, useOverview } from './StatusBar';
import type { Overview } from '../api';

/** "Lea Muster" -> "LM"; falls back to the e-mail. */
export function initials(name: string, email: string): string {
  const parts = (name || '').trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return email.slice(0, 2).toUpperCase();
}

export function Shell({ children }: { children: ReactNode }) {
  const me = useMe();
  const { signOut } = useAuth();
  const { pathname, search } = useLocation();
  // Remember where the person was, so pages can offer a back link to it (see cameFrom.ts).
  useEffect(() => trackLocation(pathname + search), [pathname, search]);
  const features = useFeatures();
  const all = sectionsFor(features, me.mode);
  const section = sectionFor(pathname, all);
  const sections = all.filter((s) => !s.hidden && (!s.adminOnly || isAdmin(me)) && (!s.ai || me.ai === true));
  const railLink = (s: Section) => (
    <NavLink key={s.href} to={s.href} end={s.href === '/'}
      className={({ isActive }) => 'rail-item' + (isActive || (s.href !== '/' && section === s) ? ' active' : '')}>
      {s.icon}
      <span>{s.label}</span>
    </NavLink>
  );

  const searchBar = searchBarFor(pathname, me.mode);

  const { data, failed } = useOverview();

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand" aria-label="Dossra Start">
          <LogoMark />
          <span>
            <Wordmark />
          </span>
        </Link>
        <div className="where">
          <span className="label">{me.office}</span>
          <span className="title">{section.title}</span>
        </div>
        <div className="topbar-spacer" />
        <NasStatus data={data} failed={failed} />
        <Menu position="bottom-end" width={240}>
          <Menu.Target>
            <button type="button" className="user-button" aria-label={`Konto von ${me.name || me.email}`}>
              {initials(me.name, me.email)}
            </button>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Label>
              {me.name || me.email}
              <br />
              {me.email} · {me.role === 'admin' ? 'Administration' : me.mode === 'privat' ? 'Familie' : 'Mitarbeitende'}
            </Menu.Label>
            <Menu.Item onClick={() => void signOut()}>Abmelden</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </header>

      <div className="shell-body">
        <nav className="rail" aria-label="Bereiche">
          {sections.filter((s) => !s.bottom).map(railLink)}
          <div className="rail-spacer" />
          {sections.filter((s) => s.bottom).map(railLink)}
        </nav>
        <div className="main">
          {/* Grundstücke searches parcels, with its own filter pills. */}
          {searchBar === 'parcels' && <ParcelSearchBar />}
          {searchBar === 'files' && <SearchBar />}
          {searchBar === null && <SearchShortcut />}
          <LicenceBanner />
          <main className="page">{children}</main>
        </div>
      </div>
      <StatusBar data={data} failed={failed} />
    </div>
  );
}

/** "● NAS verbunden" in the header: green when every switched-on source was read without error. */
export function NasStatus({ data, failed }: { data: Overview | null; failed: boolean }) {
  if (failed) return <span className="nas-status bad">Server nicht erreichbar</span>;
  if (!data) return null;
  if (data.sources === 0) return <span className="nas-status off">Keine Datenquelle</span>;
  if (data.source_problems > 0) {
    return <span className="nas-status bad" title="Details unter System › Datenquellen">NAS gestört</span>;
  }
  return <span className="nas-status ok">NAS verbunden</span>;
}
