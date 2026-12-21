/** Routes under /dateien: the file details page (the folder browser at /dateien is issue 86). Loaded on demand (pdf.js is large). */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { Placeholder } from '../Placeholder';
import { FilePage } from './FilePage';

export default function FilesRoutes() {
  return (
    <Routes>
      <Route index element={<Placeholder title="Dateien" />} />
      <Route path=":id" element={<FilePage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
