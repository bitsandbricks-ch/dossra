/** The two views of the Meldungen section: the inbox and the watched pages. */
import { NavLink } from 'react-router-dom';

export function AlertsTabs() {
  return (
    <nav aria-label="Meldungen" className="reg-tabs">
      <NavLink to="/meldungen" end>
        Eingang
      </NavLink>
      <NavLink to="/meldungen/seiten">
        Beobachtete Seiten
      </NavLink>
    </nav>
  );
}
