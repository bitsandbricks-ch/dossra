/** Routes under /dateien: the file details page. Loaded on demand (pdf.js is large). */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { FilePage } from './FilePage';

export default function FilesRoutes() {
  return (
    <Routes>
      <Route path=":id" element={<FilePage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
