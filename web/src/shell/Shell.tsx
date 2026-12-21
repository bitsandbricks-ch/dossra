/**
 * The frame around every page, as in Vigildex: section rail on the left, top bar with a 3 px
 * Waldgrün strip and "where you are", axis labels like a plan, the page on the dot grid, and the
 * status bar with the index counts.
 */
import { Menu } from '@mantine/core';
import type { ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { isAdmin, useAuth, useMe } from '../auth';
import { LicenceBanner } from '../pages/licence/LicenceBanner';
import { CommandMenu, openCommandMenu } from './CommandMenu';
import { LogoMark, Wordmark } from './Logo';
import { SECTIONS, sectionFor } from './nav';
import { StatusBar } from './StatusBar';

const AXES = 'ABCDEFGHIJKL'.split('');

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
  const { pathname } = useLocation();
  const section = sectionFor(pathname);
  const sections = SECTIONS.filter((s) => !s.adminOnly || isAdmin(me));
  const railLink = (s: (typeof SECTIONS)[number]) => (
    <NavLink key={s.href} to={s.href} end={s.href === '/'} className={({ isActive }) => 'rail-item' + (isActive ? ' active' : '')}>
      {s.icon}
      <span>{s.label}</span>
    </NavLink>
  );

  return (
    <div className="shell">
      <nav className="rail" aria-label="Bereiche">
        <Link to="/" className="rail-logo" aria-label="Dossra Start">
          <LogoMark />
        </Link>
        {sections.filter((s) => !s.bottom).map(railLink)}
        <div className="rail-spacer" />
        {sections.filter((s) => s.bottom).map(railLink)}
      </nav>

      <div className="main">
        <header className="topbar">
          <Link to="/" className="wordmark">
            <Wordmark />
          </Link>
          <div className="where">
            <span className="label">{me.office}</span>
            <span className="title">{section.title}</span>
          </div>
          <div className="topbar-spacer" />
          <button type="button" className="kbd-button" onClick={openCommandMenu} aria-label="Schnellsuche öffnen">
            Springen zu … <kbd>⌘K</kbd>
          </button>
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
                {me.email} · {me.role === 'admin' ? 'Administration' : 'Mitarbeitende'}
              </Menu.Label>
              <Menu.Item onClick={() => void signOut()}>Abmelden</Menu.Item>
            </Menu.Dropdown>
          </Menu>
        </header>

        <div className="axes" aria-hidden="true">
          {AXES.map((a) => (
            <div key={a}>
              <span>{a}</span>
            </div>
          ))}
        </div>

        <LicenceBanner />
        <main className="page">{children}</main>
        <StatusBar />
      </div>
      <CommandMenu />
    </div>
  );
}
