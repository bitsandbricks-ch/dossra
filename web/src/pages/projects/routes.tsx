/**
 * Routes under /projekte. Paths are relative to the section's path in App.tsx.
 *
 *   /projekte                 list
 *   /projekte/neu             create (admins)
 *   /projekte/:id             detail: search in the project, folders, members, norms, alerts
 *   /projekte/:id/grundstueck Grundstück tab: parcel, zone, ÖREB, building data (free public sources)
 *   /projekte/:id/chats       own chats and saved AI answers about the project
 *   /projekte/:id/bearbeiten  edit (project lead, admins)
 */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { GrundstueckPage } from './GrundstueckPage';
import { ProjectChatsPage } from './ProjectChatsPage';
import { ProjectDetailPage } from './ProjectDetailPage';
import { ProjectFormPage } from './ProjectFormPage';
import { ProjectListPage } from './ProjectListPage';
import './projects.css';

export default function ProjectsRoutes() {
  return (
    <Routes>
      <Route index element={<ProjectListPage />} />
      <Route path="neu" element={<ProjectFormPage />} />
      <Route path=":id" element={<ProjectDetailPage />} />
      <Route path=":id/grundstueck" element={<GrundstueckPage />} />
      <Route path=":id/chats" element={<ProjectChatsPage />} />
      <Route path=":id/bearbeiten" element={<ProjectFormPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
