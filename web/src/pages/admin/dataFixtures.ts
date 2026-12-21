/** Example answer of GET /api/admin/daten, for the tests (shape as the server sends it). */
import type { DataOverview, DataPart } from './api';

const part = (p: Partial<DataPart> & Pick<DataPart, 'key' | 'name'>): DataPart => ({
  description: '', source: '', access: { key: 'fair_use', label: 'Fair use', icon: '≈' }, terms: 'Bedingungen.',
  terms_url: 'https://example.org/terms', mode: 'later', own_search: false, switched_on: true, enabled: true,
  status: 'Abfrage pro Grundstück', last_ok: null, last_run: null, items: 0, can_fetch: false, ...p,
});

export const DATA_OVERVIEW: DataOverview = {
  modules: [
    {
      key: 'ch', name: 'Schweiz', subtitle: 'Grundpaket für alle Kantone', canton: null, badge: null, enabled: true,
      parts: [
        part({ key: 'ch.ausschreibungen', name: 'Ausschreibungen', description: 'öffentliche Aufträge', source: 'simap.ch',
          mode: 'feed', own_search: true, can_fetch: true, status: '2 abgerufen, 2 gespeichert', last_ok: true,
          last_run: new Date().toISOString(), items: 2 }),
        part({ key: 'ch.klima', name: 'Klima', source: 'MeteoSwiss', switched_on: false, enabled: false,
          access: { key: 'download', label: 'Download, offen', icon: '↓' } }),
      ],
    },
    {
      key: 'sz', name: 'Kanton Schwyz', subtitle: 'SZ', canton: 'SZ', badge: 'Pilot', enabled: true,
      parts: [part({ key: 'sz.amtsblatt', name: 'Amtsblatt', source: 'Amtsblatt SZ', mode: 'pending', own_search: true,
        access: { key: 'anfrage', label: 'Anfrage nötig', icon: '✉' }, status: 'Noch nicht abgefragt: Zugang wird geklärt' })],
    },
  ],
  cantons: ['UR Uri', 'LU Luzern', 'OW Obwalden', 'NW Nidwalden', 'ZH Zürich', 'AG Aargau', 'GL Glarus', 'ZG Zug',
    'GR Graubünden', 'BE Bern'].map((x) => ({ code: x.slice(0, 2), name: x.slice(3), available: false })),
  access: [
    { key: 'download', label: 'Download, offen', icon: '↓', sources: ['swisstopo', 'MeteoSwiss'] },
    { key: 'kartendienst', label: 'Nur Kartendienst', icon: '◫', sources: ['Geoportal SZ'] },
    { key: 'fair_use', label: 'Fair use', icon: '≈', sources: ['simap.ch'] },
    { key: 'anfrage', label: 'Anfrage nötig', icon: '✉', sources: ['Amtsblatt SZ'] },
  ],
};
