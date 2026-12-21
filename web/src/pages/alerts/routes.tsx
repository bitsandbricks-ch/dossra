/**
 * Routes under the Meldungen section. This folder (web/src/pages/alerts/) belongs to the Meldungen pages;
 * replace the placeholder with them. Paths here are relative to the section's path in App.tsx.
 */
import { Route, Routes } from 'react-router-dom';
import { Placeholder } from '../Placeholder';

export default function AlertsRoutes() {
  return (
    <Routes>
      <Route index element={<Placeholder title="Meldungen" />} />
      <Route path="*" element={<Placeholder title="Meldungen" />} />
    </Routes>
  );
}
