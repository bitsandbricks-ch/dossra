/**
 * Routes under the Projekte section. This folder (web/src/pages/projects/) belongs to the Projekte pages;
 * replace the placeholder with them. Paths here are relative to the section's path in App.tsx.
 */
import { Route, Routes } from 'react-router-dom';
import { Placeholder } from '../Placeholder';

export default function ProjectsRoutes() {
  return (
    <Routes>
      <Route index element={<Placeholder title="Projekte" />} />
      <Route path="*" element={<Placeholder title="Projekte" />} />
    </Routes>
  );
}
