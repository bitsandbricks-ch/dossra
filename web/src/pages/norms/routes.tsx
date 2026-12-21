/**
 * Routes under /normen (paths are relative to the section's path in App.tsx):
 *   /normen       the register (NormListPage)
 *   /normen/:id   one entry (NormDetailPage)
 */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { NormDetailPage } from './NormDetailPage';
import { NormListPage } from './NormListPage';

export default function NormsRoutes() {
  return (
    <Routes>
      <Route index element={<NormListPage />} />
      <Route path=":id" element={<NormDetailPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
