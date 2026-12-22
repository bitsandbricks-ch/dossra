/**
 * Grundstücke (board "Idee 16"): parcels and buildings found by address, parcel number, E-GRID, EGID or coordinate,
 * filtered by the pills in the search bar (ParcelSearchBar.tsx). Left: the list (or map) with "Als Excel". Right: the
 * selected parcel's summary, the Grundbuch card and the building-data modules, which open the parcel's own page
 * (ParcelPage.tsx). The map also shows every parcel in view once zoomed in.
 *
 * No owner names, ever: the Grundbuch card opens the canton's official lookup and lists land-register extracts the
 * office already filed in the project folder (only those the person may open on the NAS).
 */
import { Loader } from '@mantine/core';
import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { isAdmin, useMe } from '../../auth';
import { GrundbuchCard, ModuleCard } from './cards';
import {
  addClickedParcel,
  egid,
  exportUrl,
  parcelDetail,
  readParcelFilters,
  searchParcels,
  swiss,
  type ParcelCandidate,
  type ParcelDetail,
  type ParcelPlace,
  type ParcelRow,
  type ParcelSearch,
} from './api';

// Leaflet only loads when someone opens the map.
const ParcelMap = lazy(() => import('./ParcelMap'));

const PAGE = 50;

export function ParcelsPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const q = params.get('q') ?? '';
  const filters = readParcelFilters(params);
  const key = params.toString().replace(/(^|&)(sel|ansicht|karte)=[^&]*/g, '');
  const view = params.get('ansicht') === 'karte' ? 'karte' : 'liste';
  const [limit, setLimit] = useState(PAGE);
  const [data, setData] = useState<ParcelSearch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState<string | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [round, setRound] = useState(0); // +1 = search again, e.g. after a parcel was stored from the map

  useEffect(() => setLimit(PAGE), [key]);
  useEffect(() => {
    const ctl = new AbortController();
    setLoading(true);
    searchParcels(q, filters, limit, ctl.signal).then(
      (r) => {
        setData(r);
        setError(null);
        setLoading(false);
      },
      (e: Error) => {
        if (e.name === 'AbortError') return;
        setError(e.message);
        setLoading(false);
      },
    );
    return () => ctl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, limit, round]);

  const items = data?.items ?? [];
  const stored = useMemo(() => items.filter((x): x is ParcelRow => x.id !== null), [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const place = data?.place;
  const candidates = data?.online?.candidates ?? [];
  const selectedId = params.get('sel') ?? items[0]?.id ?? null;

  function set(name: string, value: string | null) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next, { replace: true });
  }

  /** A parcel was just stored (from the map or the online hits): select it and search again, so the list, the count
   * and the map show it without reloading the page. */
  function added(id: string) {
    set('sel', id);
    setRound((r) => r + 1);
  }

  /** Selects a parcel, or with `open` goes to its page. One from a place that is not stored yet is fetched with all
   * its data first. */
  async function choose(x: Row, open = false) {
    if (x.id) return open ? navigate(`/grundstuecke/${x.id}`) : set('sel', x.id);
    if (x.lat === null || x.lon === null) return;
    setFetching(x.egrid);
    setFetchError(null);
    try {
      const { id, zone, address, year } = await addClickedParcel(x.egrid, x.lat, x.lon);
      setData((d) => d && { ...d, items: d.items.map((y) => (y.egrid === x.egrid ? { ...y, id, zone, address, year } : y)) });
      if (open) navigate(`/grundstuecke/${id}`);
      else added(id);
    } catch (e) {
      setFetchError((e as Error).message);
    } finally {
      setFetching(null);
    }
  }

  return (
    <div className="parcels">
      <div className="parcels-main">
        <section className="card parcels-hint">
          <b>Suchen nach</b> Adresse, Parzellennummer, E-GRID, Gebäude (EGID) oder Koordinate. Was noch nicht in der Liste
          ist, holt Dossra einmal aus den öffentlichen Registern von Bund und Kanton.
        </section>
        <section className="card parcels-results" aria-busy={loading}>
          <div className="parcels-head">
            <b>{data ? `${swiss(data.total)} ${data.total === 1 ? 'Grundstück' : 'Grundstücke'}` : 'Grundstücke'}</b>
            <span className="muted">{q ? 'passen zur Suche und zu den Filtern' : 'passen zu den Filtern'}</span>
            {loading && <Loader size="xs" color="dark" aria-label="Lädt" />}
            <span className="spacer" />
            <span className="segmented" role="group" aria-label="Ansicht">
              <button type="button" className={view === 'liste' ? 'on' : ''} aria-pressed={view === 'liste'}
                onClick={() => set('ansicht', null)}>Liste</button>
              <button type="button" className={view === 'karte' ? 'on' : ''} aria-pressed={view === 'karte'}
                onClick={() => set('ansicht', 'karte')}>Karte</button>
            </span>
            <a className="ghost-button" href={exportUrl(q, filters)} download>Als Excel</a>
          </div>
          {error && <p className="parcels-empty">{error}</p>}
          {!error && data && items.length === 0 && candidates.length === 0 && (
            <p className="parcels-empty">
              Kein Grundstück gefunden.
              {data.online?.note && <> {data.online.note}</>}
            </p>
          )}
          {data?.online?.found && <p className="parcels-online">Neu aus den öffentlichen Registern geholt und gespeichert.</p>}
          {!error && place && <PlaceNote place={place} />}
          {!error && items.length > 0 && data?.online?.note && <p className="parcels-online">{data.online.note}</p>}
          {fetchError && <p className="parcels-online" role="alert">{fetchError}</p>}
          {items.length > 0 && view === 'liste' && (
            <ParcelTable items={items} selected={selectedId} fetching={fetching} onSelect={choose} />
          )}
          {items.length > 0 && view === 'karte' && (
            <Suspense fallback={<div className="parcel-map" />}>
              <ParcelMap items={stored} centre={place && items.length ? items : undefined} selected={selectedId} onSelect={(id) => set('sel', id)}
                onAdded={added} fitKey={key}
                basemap={params.get('karte') === 'osm' ? 'osm' : 'geoadmin'}
                onBasemap={(b) => set('karte', b === 'osm' ? 'osm' : null)} />
            </Suspense>
          )}
          {data && items.length < data.total && (
            <div className="parcels-more">
              <button type="button" className="ghost-button" onClick={() => setLimit((l) => l + PAGE)}>
                Weitere {Math.min(PAGE, data.total - items.length)} laden
              </button>
            </div>
          )}
        </section>
        {!error && candidates.length > 0 && <Candidates items={candidates} more={data?.online?.more ?? false} />}
      </div>
      <aside className="parcels-side">
        {selectedId ? <ParcelSide id={selectedId} /> : <section className="card parcel-card muted">Kein Grundstück gewählt.</section>}
        <ModuleCard parcelId={selectedId} />
      </aside>
    </div>
  );
}

/** Parcels with the typed number elsewhere in Switzerland. Choosing one searches its E-GRID, which stores it. */
function Candidates({ items, more }: { items: ParcelCandidate[]; more: boolean }) {
  return (
    <section className="card parcels-results" aria-label="In den öffentlichen Registern">
      <div className="parcels-head">
        <b>In den öffentlichen Registern</b>
        <span className="muted">noch nicht gespeichert, wähle das gesuchte Grundstück</span>
      </div>
      {more && (
        <p className="parcels-online">
          Diese Nummer gibt es in vielen Gemeinden, hier stehen die ersten {items.length}. Wähle oben einen Kanton oder
          schreibe die Gemeinde dazu, zum Beispiel "Ingenbohl {items[0].number}".
        </p>
      )}
      <table className="parcel-table">
        <thead>
          <tr>
            <th>Parzelle</th>
            <th>Kanton</th>
            <th>E-GRID</th>
          </tr>
        </thead>
        <tbody>
          {items.map((x) => (
            <tr key={x.egrid}>
              <td className="parcel-no">
                <Link to={`/grundstuecke?q=${x.egrid}`}>{x.municipality} {x.number}</Link>
              </td>
              <td>{x.canton}</td>
              <td className="mono muted">{x.egrid}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

type Row = ParcelSearch['items'][number];

/** Which place the list covers, and the same name elsewhere. */
function PlaceNote({ place }: { place: ParcelPlace }) {
  return (
    <p className="parcels-online">
      Alle Parzellen auf {place.size_m} × {place.size_m} m rund um das Zentrum von {place.name} ({place.of ? `${place.of} ` : ''}{place.canton}).
      {place.truncated && ' Hier ist es zu dicht für eine vollständige Liste, es fehlen einzelne.'}
      {' '}Weiter aussen: Nummer dazu schreiben oder auf der Karte näher zoomen. Die Zone kennt Dossra erst, wenn ein
      Grundstück geöffnet wurde.
      {place.others.length > 0 && (
        <> Auch: {place.others.map((x, i) => (
          <span key={x}>{i > 0 && ', '}<Link to={`/grundstuecke?q=${encodeURIComponent(x)}`}>{x}</Link></span>
        ))}.</>
      )}
    </p>
  );
}

function ParcelTable({ items, selected, fetching, onSelect }: {
  items: Row[];
  selected: string | null;
  fetching: string | null;
  onSelect: (x: Row, open?: boolean) => void;
}) {
  return (
    <table className="parcel-table">
      <thead>
        <tr>
          <th>Parzelle</th>
          <th>Adresse</th>
          <th>Zone</th>
          <th className="num">m²</th>
          <th>Baujahr</th>
          <th>Unser Projekt</th>
        </tr>
      </thead>
      <tbody>
        {items.map((x) => (
          <tr key={x.egrid} className={x.id !== null && x.id === selected ? 'selected' : ''} onClick={() => onSelect(x)}
            aria-selected={x.id !== null && x.id === selected} aria-busy={x.egrid === fetching}>
            <td className="parcel-no">
              {/* The name opens the parcel's page; a click elsewhere in the row selects it for the side card. */}
              {x.id ? (
                <Link to={`/grundstuecke/${x.id}`} onClick={(e) => e.stopPropagation()}>{x.label}</Link>
              ) : (
                <button type="button" className="link-reset" onClick={(e) => { e.stopPropagation(); onSelect(x, true); }}>
                  {x.label}
                </button>
              )}
              {x.egrid === fetching && <Loader size={12} color="dark" ml={8} aria-label="Lädt" />}
            </td>
            <td>{x.address ?? <span className="none">–</span>}</td>
            <td>{x.zone ? <span className="zone-pill">{x.zone}</span> : <span className="none">–</span>}</td>
            <td className="num mono">{swiss(x.area_m2)}</td>
            <td className="mono muted">{x.year ?? '–'}</td>
            <td>
              {x.project ? (
                <Link to={`/projekte/${x.project.id}`} className="pnr" title={x.project.name} onClick={(e) => e.stopPropagation()}>
                  {x.project.number}
                </Link>
              ) : <span className="none">–</span>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ParcelSide({ id }: { id: string }) {
  const me = useMe();
  const [d, setD] = useState<ParcelDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setError(null);
    parcelDetail(id).then((x) => live && setD(x), (e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [id]);

  if (error) return <section className="card parcel-card">{error}</section>;
  if (!d || d.id !== id) return <section className="card parcel-card"><Loader size="xs" color="dark" aria-label="Lädt" /></section>;

  const main = d.buildings.find((b) => b.year === d.year) ?? d.buildings[0];
  const project = d.projects[0];
  const newProject = new URLSearchParams({
    adresse: d.address ?? '', gemeinde: d.municipality, kanton: d.canton, egrid: d.egrid,
  });
  const oereb = [d.noise_level, d.oereb_note === 'keine weitere Einschränkung' && d.noise_level ? 'sonst keine Einschränkung' : d.oereb_note]
    .filter(Boolean).join(' · ');

  return (
    <>
      <section className="card parcel-card" aria-label="Grundstück">
        <h2 className="parcel-card-title">{d.label}{d.address ? ` · ${d.address}` : ''}</h2>
        <dl className="parcel-facts">
          <dt>Zone</dt>
          <dd>{d.zone_text ?? d.zone ?? '–'}</dd>
          <dt>Fläche</dt>
          <dd>{d.area_m2 ? `${swiss(d.area_m2)} m²` : '–'}</dd>
          <dt>Gebäude</dt>
          <dd>
            {main ? (
              <>EGID {egid(main.egid)}{main.year ? ` · ${main.year}` : ''}{main.dwellings ? ` · ${main.dwellings} Whg.` : ''}
                {d.buildings.length > 1 && <span className="muted"> · +{d.buildings.length - 1}</span>}</>
            ) : 'keines'}
          </dd>
          <dt>ÖREB</dt>
          <dd>{oereb || '–'}</dd>
          <dt>Projekt</dt>
          <dd>
            {project ? <><Link to={`/projekte/${project.id}`} className="pnr">{project.number}</Link> {project.name}</> : <span className="muted">keines</span>}
          </dd>
        </dl>
        <div className="parcel-actions">
          <Link to={`/grundstuecke/${d.id}`} className="parcel-primary">Alle Daten</Link>
          {isAdmin(me) && <Link to={`/projekte/neu?${newProject.toString()}`} className="ghost-button">Neues Projekt hier</Link>}
        </div>
        <p className="parcel-source">Quelle: {d.source}{d.fetched_at ? `, Stand ${new Date(d.fetched_at).toLocaleDateString('de-CH')}` : ''}. Recherchehilfe, keine verbindliche Auskunft.</p>
      </section>

      <GrundbuchCard d={d} />
    </>
  );
}
