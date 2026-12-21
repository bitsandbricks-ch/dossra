/**
 * Routes under /meldungen (paths are relative to the section's path in App.tsx):
 *   /meldungen          the alert inbox (AlertsPage)
 *   /meldungen/seiten   watched public pages (WatchesPage)
 */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { AlertsPage } from './AlertsPage';
import { WatchesPage } from './WatchesPage';

export default function AlertsRoutes() {
  return (
    <Routes>
      <Route index element={<AlertsPage />} />
      <Route path="seiten" element={<WatchesPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
