/**
 * Routes under the System section (/admin/*). App.tsx shows them to admins only; the server checks again
 * (403 for everyone else). Paths here are relative to /admin.
 */
import { Navigate, Route, Routes } from 'react-router-dom';
import { LicencePage } from '../licence/LicencePage';
import { useFeatures } from '../../features';
import { AreaOffPage } from '../AreaOffPage';
import { NotFoundPage } from '../NotFoundPage';
import './admin.css';
import { AdminHome } from './AdminHome';
import { DataModulesPage } from './DataModulesPage';
import { DuplicatesPage } from './DuplicatesPage';
import { FeaturesPage } from './FeaturesPage';
import { JobPage } from './JobPage';
import { SourceDetailPage } from './SourceDetailPage';
import { NewSourcePage, SourcesPage } from './SourcesPage';
import { TasksPage } from './TasksPage';
import { UsersPage } from './UsersPage';

export default function AdminRoutes() {
  const features = useFeatures();
  return (
    <div className="admin">
      <Routes>
        <Route index element={<AdminHome />} />
        <Route path="quellen" element={<SourcesPage />} />
        <Route path="quellen/neu" element={<NewSourcePage />} />
        <Route path="quellen/:id" element={<SourceDetailPage />} />
        <Route path="funktionen" element={<FeaturesPage />} />
        <Route path="doppelte" element={features.areas.duplicates ? <DuplicatesPage /> : <AreaOffPage area="duplicates" />} />
        <Route path="funktionen/daten" element={<DataModulesPage />} />
        <Route path="personen" element={<UsersPage />} />
        <Route path="aufgaben" element={<TasksPage />} />
        <Route path="aufgaben/:id" element={<JobPage />} />
        {/* Old addresses from before the Aufgaben page. */}
        <Route path="auftraege" element={<Navigate to="/admin/aufgaben" replace />} />
        <Route path="zeitplaene" element={<Navigate to="/admin/aufgaben?ansicht=zeitplan" replace />} />
        <Route path="lizenz" element={<LicencePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </div>
  );
}
