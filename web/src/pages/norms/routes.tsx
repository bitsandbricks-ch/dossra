/**
 * Routes under /normen (paths are relative to the section's path in App.tsx). The list moved to /grundlagen
 * (GrundlagenPage, board "Idee 14"); /normen still opens one entry, and the old list address redirects.
 *   /normen       -> /grundlagen
 *   /normen/:id   one entry (NormDetailPage)
 */
import { Navigate, Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { NormDetailPage } from './NormDetailPage';

export default function NormsRoutes() {
  return (
    <Routes>
      <Route index element={<Navigate to="/grundlagen" replace />} />
      <Route path=":id" element={<NormDetailPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
