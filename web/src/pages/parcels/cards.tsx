/** Cards shared by the Grundstücke list (side column) and a parcel's own page. */
import { Link } from 'react-router-dom';
import type { ParcelDetail } from './api';

export function GrundbuchCard({ d }: { d: ParcelDetail }) {
  return (
    <section className="card parcel-card" aria-label="Grundbuch">
      <h2 className="parcel-card-title">Grundbuch</h2>
      <dl className="parcel-facts">
        <dt>Grundbuchblatt</dt>
        <dd>{d.grundbuch.blatt}</dd>
        <dt>Dienstbarkeiten</dt>
        <dd>im ÖREB-Auszug nicht enthalten</dd>
        <dt>Eigentum</dt>
        <dd>Abfrage beim Kanton</dd>
      </dl>
      {d.grundbuch.extracts.length > 0 && (
        <ul className="parcel-extracts">
          {d.grundbuch.extracts.map((x) => (
            <li key={x.id}><Link to={`/dateien/${x.id}`} title={x.path}>{x.name}</Link></li>
          ))}
        </ul>
      )}
      <div className="parcel-actions">
        {d.grundbuch.owner_lookup ? (
          <a className="parcel-outline" href={d.grundbuch.owner_lookup.url} target="_blank" rel="noreferrer"
            title={d.grundbuch.owner_lookup.note ?? undefined}>
            {d.grundbuch.owner_lookup.label} ↗
          </a>
        ) : (
          <span className="parcel-outline disabled">Eigentümerauskunft beim Grundbuchamt {d.canton}</span>
        )}
      </div>
      <p className="parcel-note">
        Eigentümer sind Personendaten: Dossra holt und speichert sie nicht, sondern öffnet die offizielle Abfrage des
        Kantons. Grundbuchauszüge, die ihr bestellt habt, findet Dossra im Projektordner.
      </p>
    </section>
  );
}

/** The building-data modules. `key` is the section's anchor on the parcel page and its key in SECTIONS on the server
 * (backend modules/parcel_data.py). */
export const MODULES = [
  { key: 'baugesuche', icon: '§', name: 'Baugesuche und Bewilligungen', source: 'aus den Amtsblättern' },
  { key: 'ausschreibungen', icon: '⚑', name: 'Ausschreibungen', source: 'simap.ch' },
  { key: 'gwr', icon: '▦', name: 'Gebäuderegister (GWR)', source: 'Baujahr, Wohnungen, Heizung' },
  { key: 'inventare', icon: '◎', name: 'Denkmalschutz und Inventare', source: 'ISOS, kantonale Inventare' },
  { key: 'gefahren', icon: '≋', name: 'Gefahren, Lärm, Altlasten', source: 'geo.admin.ch, Kantone' },
  { key: 'zonen', icon: '▤', name: 'Zonen und Nutzungsplanung', source: 'geodienste.ch, Kantone' },
] as const;

export type ModuleKey = (typeof MODULES)[number]['key'];

/** Each row opens its section on the parcel's page. */
export function ModuleCard({ parcelId }: { parcelId: string | null }) {
  return (
    <section className="card parcel-card" aria-label="Weitere Bau-Daten im Modul">
      <h2 className="parcel-card-title">Weitere Bau-Daten im Modul</h2>
      {MODULES.map((m) => {
        const row = (
          <>
            <span className="module-icon" aria-hidden>{m.icon}</span>
            <span className="module-name">{m.name}</span>
            <span className="module-src">{m.source}</span>
          </>
        );
        return parcelId
          ? <Link key={m.key} to={`/grundstuecke/${parcelId}#${m.key}`} className="module-row">{row}</Link>
          : <div key={m.key} className="module-row">{row}</div>;
      })}
    </section>
  );
}
