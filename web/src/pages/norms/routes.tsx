/**
 * Routes under the Normenregister section. This folder (web/src/pages/norms/) belongs to the Normenregister pages;
 * replace the placeholder with them. Paths here are relative to the section's path in App.tsx.
 */
import { Route, Routes } from 'react-router-dom';
import { Placeholder } from '../Placeholder';

export default function NormsRoutes() {
  return (
    <Routes>
      <Route index element={<Placeholder title="Normenregister" />} />
      <Route path="*" element={<Placeholder title="Normenregister" />} />
    </Routes>
  );
}
