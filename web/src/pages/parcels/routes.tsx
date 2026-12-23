/**
 * Routes under /grundstuecke (module "Grundstücke und Gebäude", board "Idee 16").
 *
 *   /grundstuecke?q=&kanton=&gemeinde=&zone=&flaeche=&baujahr=&projekt=&sel=&ansicht=karte
 *   /grundstuecke/<id>   all data about one parcel, one section per data module
 *
 * The search bar for this section is ParcelSearchBar (the shell shows it instead of the file search bar).
 */
import { Route, Routes } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { ParcelPage } from './ParcelPage';
import { ParcelsPage } from './ParcelsPage';
import './parcels.css';

export default function ParcelsRoutes() {
  return (
    <Routes>
      <Route index element={<ParcelsPage />} />
      <Route path=":id" element={<ParcelPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
