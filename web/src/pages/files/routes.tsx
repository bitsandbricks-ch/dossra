/**
 * Routes under /dateien: the folder browser (/dateien, /dateien/ordner/<source id>?pfad=…, Idee 7) and the file details
 * page (/dateien/<id>). Loaded on demand (pdf.js is large).
 */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { FilePage } from './FilePage';
import { FolderPage, FolderSourcesPage } from './FolderPage';

export default function FilesRoutes() {
  return (
    <Routes>
      <Route index element={<FolderSourcesPage />} />
      <Route path="ordner/:sourceId" element={<FolderPage />} />
      <Route path=":id" element={<FilePage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
