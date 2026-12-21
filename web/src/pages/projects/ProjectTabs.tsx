/**
 * The tab switch at the top right of a project page (board "Idee 15"): Übersicht and Grundstück.
 * Each tab is its own address, so a link can open the Grundstück tab directly.
 */
import { NavLink } from 'react-router-dom';

export function ProjectTabs({ projectId }: { projectId: string }) {
  const base = `/projekte/${encodeURIComponent(projectId)}`;
  return (
    <nav className="pj-tabs" aria-label="Projektbereiche">
      <NavLink to={base} end>
        Übersicht
      </NavLink>
      <NavLink to={`${base}/grundstueck`}>Grundstück</NavLink>
    </nav>
  );
}
