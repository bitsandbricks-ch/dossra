/**
 * Privat mode routes (DOSSRA_MODE=privat): Start at "/", the search at "/suche", Steuern and Fristen. Dateien, Fotos
 * and Grundlagen are placeholders until their own pages are built (issues 86 and 89). docs/privat.md.
 */
import { Route } from 'react-router-dom';
import { Placeholder } from '../Placeholder';
import { SearchPage } from '../search/SearchPage';
import { FristenPage } from './FristenPage';
import { StartPage } from './StartPage';
import { SteuernPage } from './SteuernPage';

export const privatRoutes = [
  <Route key="start" path="/" element={<StartPage />} />,
  <Route key="suche" path="/suche" element={<SearchPage />} />,
  <Route key="steuern" path="/steuern" element={<SteuernPage />} />,
  <Route key="fristen" path="/fristen" element={<FristenPage />} />,
  <Route key="fotos" path="/fotos" element={<Placeholder title="Fotos" />} />,
  <Route key="grundlagen" path="/grundlagen" element={<Placeholder title="Grundlagen" />} />,
];
