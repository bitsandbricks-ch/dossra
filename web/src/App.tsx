/**
 * Routes. The shell (rail, top bar, status bar) stays while pages change inside it.
 *
 * Each area owns its own folder and its own routes file, so pages can be built without touching
 * this file: pages/projects/routes.tsx, pages/norms/routes.tsx (and /grundlagen), pages/alerts/routes.tsx,
 * pages/admin/routes.tsx, pages/saved/routes.tsx, pages/home/routes.tsx (privat mode). See docs/web.md.
 */
import { BnbProvider } from '@bitsandbricks/ui';
import { Loader, MantineProvider } from '@mantine/core';
import { lazy, Suspense, type ReactElement } from 'react';
import { Link, Navigate, Route, Routes, useLocation, useSearchParams } from 'react-router-dom';
import { AuthProvider, isAdmin, useAuth } from './auth';
import { DEFAULT_FEATURES, type AreaKey } from './features';
import { AreaOffPage } from './pages/AreaOffPage';
import { LoginPage } from './pages/LoginPage';
import { NotFoundPage } from './pages/NotFoundPage';
import AdminRoutes from './pages/admin/routes';
import AlertsRoutes from './pages/alerts/routes';
import { GrundlagenPage } from './pages/norms/GrundlagenPage';
import { ChatPage } from './pages/chat/ChatPage';
import NormsRoutes from './pages/norms/routes';
import ParcelsRoutes from './pages/parcels/routes';
import ProjectsRoutes from './pages/projects/routes';
import SavedRoutes from './pages/saved/routes';
import { privatRoutes } from './pages/home/routes';
import { SearchPage } from './pages/search/SearchPage';
import { SetupPage } from './pages/setup/SetupPage';
import { TagsPage } from './pages/tags/TagsPage';
import { Shell } from './shell/Shell';
import { theme } from './theme';

// The file page brings pdf.js along, so it is loaded only when a file is opened.
const FilesRoutes = lazy(() => import('./pages/files/routes'));

export function App() {
  return (
    <MantineProvider theme={theme} defaultColorScheme="light" forceColorScheme="light">
      <BnbProvider theme={theme} locale="de" link={Link} useSearchParams={useSearchParams} defaultColorScheme="light">
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </BnbProvider>
    </MantineProvider>
  );
}

function AppRoutes() {
  const { user } = useAuth();
  // First visit in this tab: a plain page while we ask who is signed in (a spinner here flashed on every refresh).
  if (user === undefined) return <div className="boot" aria-busy="true" />;
  if (user === null) return <LoginPage />;
  const features = user.features ?? DEFAULT_FEATURES;
  // An area switched off under System › Funktionen: its pages say so instead of showing (its data stays).
  const area = (key: AreaKey, page: ReactElement) => (features.areas[key] ? page : <AreaOffPage area={key} />);
  return (
    <Shell>
      {isAdmin(user) && !features.setup_done && <SetupRedirect />}
      <Routes>
        {user.mode === 'privat' ? (
          // At home (DOSSRA_MODE=privat): Start at "/", the search at "/suche" (docs/privat.md).
          privatRoutes
        ) : (
          <>
            <Route path="/" element={<SearchPage />} />
            <Route path="/projekte/*" element={area('projects', <ProjectsRoutes />)} />
            <Route path="/grundlagen" element={area('norms', <GrundlagenPage />)} />
            <Route path="/normen/*" element={area('norms', <NormsRoutes />)} />
            <Route path="/meldungen/*" element={area('norms', <AlertsRoutes />)} />
            <Route path="/grundstuecke/*" element={area('parcels', <ParcelsRoutes />)} />
            <Route path="/suche" element={<Navigate to="/" replace />} />
          </>
        )}
        <Route path="/einrichtung" element={isAdmin(user) ? <SetupPage /> : <NotFoundPage />} />
        <Route path="/chat/:id?" element={<ChatPage />} />
        <Route path="/gespeichert/*" element={<SavedRoutes />} />
        <Route path="/tags" element={<TagsPage />} />
        <Route path="/dateien/*" element={<Suspense fallback={<Loader color="dark" size="sm" aria-label="Lädt" />}><FilesRoutes /></Suspense>} />
        <Route path="/admin/*" element={isAdmin(user) ? <AdminRoutes /> : <NotFoundPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Shell>
  );
}

/** First start: admins pick a preset before anything else (board "Idee 19"). "Später" keeps the default. */
function SetupRedirect() {
  const { pathname } = useLocation();
  return pathname === '/einrichtung' ? null : <Navigate to="/einrichtung" replace />;
}
