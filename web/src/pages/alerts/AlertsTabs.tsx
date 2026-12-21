/** The two views of the Meldungen section: the inbox and the watched pages. */
import { NavLink } from 'react-router-dom';

export function AlertsTabs() {
  const cls = ({ isActive }: { isActive: boolean }) => (isActive ? 'chip' : 'chip-add');
  return (
    <nav aria-label="Meldungen" style={{ display: 'flex', gap: 8 }}>
      <NavLink to="/meldungen" end className={cls} style={{ textDecoration: 'none' }}>
        Eingang
      </NavLink>
      <NavLink to="/meldungen/seiten" className={cls} style={{ textDecoration: 'none' }}>
        Beobachtete Seiten
      </NavLink>
    </nav>
  );
}
