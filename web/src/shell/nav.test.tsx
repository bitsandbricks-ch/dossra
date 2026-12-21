import { searchBarFor } from './nav';

describe('searchBarFor', () => {
  it.each(['/', '/dateien', '/dateien/ordner/nas-1', '/grundlagen'])('shows the file search on %s', (path) => {
    expect(searchBarFor(path)).toBe('files');
  });

  it('shows the parcel search on Grundstücke', () => {
    expect(searchBarFor('/grundstuecke')).toBe('parcels');
  });

  it.each([
    '/dateien/42', '/projekte', '/projekte/neu', '/projekte/7', '/projekte/7/grundstueck', '/gespeichert', '/normen/7',
    '/meldungen', '/meldungen/seiten', '/einrichtung', '/admin', '/admin/aufgaben', '/admin/lizenz', '/gibt-es-nicht',
  ])('shows no search bar on %s', (path) => {
    expect(searchBarFor(path)).toBeNull();
  });

  it('shows it at home on Start, the search page and Dateien only', () => {
    for (const path of ['/', '/suche', '/dateien']) expect(searchBarFor(path, 'privat')).toBe('files');
    for (const path of ['/fotos', '/steuern', '/fristen', '/grundlagen']) expect(searchBarFor(path, 'privat')).toBeNull();
  });
});
