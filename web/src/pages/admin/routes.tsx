/**
 * Routes under the System section (/admin/*). App.tsx shows them to admins only; the server checks again
 * (403 for everyone else). Paths here are relative to /admin.
 */
import { Route, Routes } from 'react-router-dom';
import { LicencePage } from '../licence/LicencePage';
import { NotFoundPage } from '../NotFoundPage';
import './admin.css';
import { AdminHome } from './AdminHome';
import { JobsPage } from './JobsPage';
import { SchedulesPage } from './SchedulesPage';
import { SourceDetailPage } from './SourceDetailPage';
import { NewSourcePage, SourcesPage } from './SourcesPage';
import { UsersPage } from './UsersPage';

export default function AdminRoutes() {
  return (
    <div className="admin">
      <Routes>
        <Route index element={<AdminHome />} />
        <Route path="quellen" element={<SourcesPage />} />
        <Route path="quellen/neu" element={<NewSourcePage />} />
        <Route path="quellen/:id" element={<SourceDetailPage />} />
        <Route path="personen" element={<UsersPage />} />
        <Route path="auftraege" element={<JobsPage />} />
        <Route path="zeitplaene" element={<SchedulesPage />} />
        <Route path="lizenz" element={<LicencePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </div>
  );
}
