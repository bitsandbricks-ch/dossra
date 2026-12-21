/** Routes under Gespeichert (web/src/pages/saved/). Paths are relative to the section's path in App.tsx. */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { SavedSearchesPage } from './SavedSearchesPage';

export default function SavedRoutes() {
  return (
    <Routes>
      <Route index element={<SavedSearchesPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
