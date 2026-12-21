/**
 * Routes under the System section. This folder (web/src/pages/admin/) belongs to the System pages;
 * replace the placeholder with them. Paths here are relative to the section's path in App.tsx.
 */
import { Route, Routes } from 'react-router-dom';
import { Placeholder } from '../Placeholder';

export default function AdminRoutes() {
  return (
    <Routes>
      <Route index element={<Placeholder title="System" />} />
      <Route path="*" element={<Placeholder title="System" />} />
    </Routes>
  );
}
