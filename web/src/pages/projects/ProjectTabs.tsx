/**
 * The tab switch at the top right of a project page (boards "Idee 15" and "Idee 22"). Übersicht is Basis, Chats shows while AI answers are on; the other
 * tabs come from the project's type (parts in type_info), so a Tech project shows no Grundstück tab.
 * Each tab is its own address, so a link can open the Grundstück tab directly.
 */
import { NavLink } from 'react-router-dom';
import { useOptionalUser } from '../../auth';
import type { ProjectPart } from './api';

export function ProjectTabs({ projectId, parts }: { projectId: string; parts: ProjectPart[] }) {
  const base = `/projekte/${encodeURIComponent(projectId)}`;
  // Only Übersicht: no switch at all.
  const chats = useOptionalUser()?.ai === true;
  if (parts.length === 0 && !chats) return null;
  return (
    <nav className="pj-tabs" aria-label="Projektbereiche">
      <NavLink to={base} end>
        Übersicht
      </NavLink>
      {parts.includes('grundstueck') && <NavLink to={`${base}/grundstueck`}>Grundstück</NavLink>}
      {chats && <NavLink to={`${base}/chats`}>Chats</NavLink>}
    </nav>
  );
}
