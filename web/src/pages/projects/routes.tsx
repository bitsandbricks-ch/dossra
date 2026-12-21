/**
 * Routes under /projekte. Paths are relative to the section's path in App.tsx.
 *
 *   /projekte                 list
 *   /projekte/neu             create (admins)
 *   /projekte/:id             detail: search in the project, folders, members, norms, alerts
 *   /projekte/:id/bearbeiten  edit (project lead, admins)
 */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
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
      <Route path=":id/bearbeiten" element={<ProjectFormPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
