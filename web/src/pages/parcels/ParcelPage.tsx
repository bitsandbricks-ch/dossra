/**
 * Everything Dossra knows about one parcel (/grundstuecke/<id>), with or without a project: the parcel, then one
 * section per building-data module (cards.tsx, MODULES).
 *
 * The server asks the sources in a job and keeps the answers (backend modules/parcel_data.py); the page polls while
 * it runs. Each section says plainly when nothing was found or a source is off, and links the official source, opened
 * at this place where the source allows it. Nothing is guessed.
 */
import { Loader } from '@mantine/core';
import { useEffect, useState, type ReactNode } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { formatDate } from '../../format';
import {
  egid, parcelData, parcelDetail, refreshParcel, refreshParcelData, swiss, type ParcelData, type ParcelDetail, type ParcelPart,
} from './api';
import { ImportsCard } from './ImportsCard';
import { GrundbuchCard, ModuleCard, MODULES, type ModuleKey } from './cards';

const POLL_MS = 3000;

export function ParcelPage() {
  const { id = '' } = useParams();
  const { hash } = useLocation();
  const [d, setD] = useState<ParcelDetail | null>(null);
  const [data, setData] = useState<ParcelData | null>(null);
  const [dataError, setDataError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [round, setRound] = useState(0); // +1 = read the modules' data again

  useEffect(() => {
    let live = true;
    setD(null);
    setError(null);
    parcelDetail(id).then((x) => live && setD(x), (e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [id]);

  // The modules' data: asked again every few seconds while the server is still reading a source.
  useEffect(() => {
    let live = true;
    let timer = 0;
    setData(null);
    setDataError(null);
    const load = () => parcelData(id).then(
      (x) => {
        if (!live) return;
        setData(x);
        if (x.running || x.sections.some((y) => y.parts.some((p) => p.status === 'laeuft'))) timer = window.setTimeout(load, POLL_MS);
      },
      (e: Error) => live && setDataError(e.message),
    );
    void load();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [id, round]);

  // A module row links to its section: scroll there once the parcel is loaded, and again when the sections fill.
  const loaded = data !== null;
  useEffect(() => {
    if (d && hash) document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: 'start' });
  }, [d, hash, loaded]);

  async function refresh() {
    setBusy(true);
    setError(null);
    try {
      setD(await refreshParcel(id));
      await refreshParcelData(id);
      setRound((n) => n + 1);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das ging nicht. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="parcel-page">
      <Link to="/grundstuecke" className="parcel-back">‹ Alle Grundstücke</Link>
      {error && <div className="notice error" role="alert">{error}</div>}
      {!d && !error && <Loader size="xs" color="dark" aria-label="Lädt" />}
      {d && (
        <>
          <h1>{d.label}{d.address && <span className="muted"> · {d.address}</span>}</h1>
          <div className="parcels">
            <div className="parcels-main">
              <ParcelCard d={d} busy={busy} onRefresh={refresh} />
              <GwrSection d={d} />
              {MODULES.filter((m) => m.key !== 'gwr').map((m) => (
                <DataSection key={m.key} module={m.key} d={d} parts={data?.sections.find((x) => x.key === m.key)?.parts} />
              ))}
              {dataError && <div className="notice error" role="alert">{dataError}</div>}
              <ImportsCard parcelId={d.id} />
            </div>
            <aside className="parcels-side">
              <ModuleCard parcelId={d.id} />
              <GrundbuchCard d={d} />
            </aside>
          </div>
        </>
      )}
    </div>
  );
}

function ParcelCard({ d, busy, onRefresh }: { d: ParcelDetail; busy: boolean; onRefresh: () => void }) {
  const me = useMe();
  const newProject = new URLSearchParams({
    adresse: d.address ?? '', gemeinde: d.municipality, kanton: d.canton, egrid: d.egrid,
  });
  return (
    <section className="card parcel-card" aria-label="Grundstück">
      <h2 className="parcel-card-title">Grundstück</h2>
      <dl className="parcel-facts">
        <dt>Parzelle</dt>
        <dd>{d.number}, {d.municipality} {d.canton}</dd>
        <dt>E-GRID</dt>
        <dd className="mono">{d.egrid}</dd>
        <dt>Fläche</dt>
        <dd>{d.area_m2 ? `${swiss(d.area_m2)} m²` : <span className="muted">nicht gefunden</span>}</dd>
        <dt>Zone</dt>
        <dd>{d.zone_text ?? d.zone ?? <span className="muted">nicht gefunden</span>}</dd>
        {d.e && d.n && (
          <>
            <dt>Koordinaten</dt>
            <dd className="mono">{swiss(d.e)}, {swiss(d.n)}</dd>
          </>
        )}
        <dt>Projekte</dt>
        <dd>
          {d.projects.length === 0 && <span className="muted">keines</span>}
          {d.projects.map((p) => (
            <div key={p.id}>
              <Link to={`/projekte/${p.id}`} className="pnr">{p.number}</Link> {p.name} ·{' '}
              <Link to={`/projekte/${p.id}/grundstueck`}>ÖREB und Karten im Projekt</Link>
            </div>
          ))}
        </dd>
      </dl>
      <div className="parcel-actions">
        <button type="button" className="ghost-button" onClick={onRefresh} disabled={busy}>
          {busy ? 'Wird aktualisiert …' : 'Jetzt aktualisieren'}
        </button>
        {isAdmin(me) && <Link to={`/projekte/neu?${newProject.toString()}`} className="ghost-button">Neues Projekt hier</Link>}
      </div>
      <Source d={d} />
    </section>
  );
}

function GwrSection({ d }: { d: ParcelDetail }) {
  return (
    <Section module="gwr">
      {d.buildings.length === 0 ? (
        <p className="parcel-pending">Kein Gebäude auf dieser Parzelle gefunden.</p>
      ) : (
        <div className="parcel-scroll">
          <table className="parcel-table plain">
            <thead>
              <tr><th>EGID</th><th>Adresse</th><th>Baujahr</th><th className="num">Whg.</th><th>Heizung</th><th>Art</th></tr>
            </thead>
            <tbody>
              {d.buildings.map((b) => (
                <tr key={b.egid}>
                  <td className="mono">{egid(b.egid)}</td>
                  <td>{b.address ?? '–'}</td>
                  <td className="mono">{b.year ?? '–'}</td>
                  <td className="num mono">{b.dwellings ?? '–'}</td>
                  <td>{b.heating ?? '–'}</td>
                  <td>{b.category ?? '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Source d={d} />
    </Section>
  );
}

function Section({ module, children }: { module: ModuleKey; children: ReactNode }) {
  const m = MODULES.find((x) => x.key === module)!;
  return (
    <section id={m.key} className="card parcel-card parcel-section" aria-label={m.name}>
      <h2 className="parcel-card-title">{m.name}</h2>
      {children}
    </section>
  );
}

/** The official sources, for what Dossra does not show (yet). */
function links(module: ModuleKey, d: ParcelDetail): [string, string][] {
  switch (module) {
    case 'baugesuche': return [['Amtsblattportal', 'https://www.amtsblattportal.ch']];
    case 'ausschreibungen': return [['simap.ch', 'https://www.simap.ch']];
    case 'inventare': return [
      ['ISOS', geoAdmin(d, 'ch.bak.bundesinventar-schuetzenswerte-ortsbilder')],
      ['Kulturgüter (KGS)', geoAdmin(d, 'ch.babs.kulturgueter')],
      ['Historische Verkehrswege (IVS)', geoAdmin(d, 'ch.astra.ivs-nat')],
    ];
    case 'gefahren': return [
      ['Oberflächenabfluss', geoAdmin(d, 'ch.bafu.gefaehrdungskarte-oberflaechenabfluss')],
      ['Strassenlärm', geoAdmin(d, 'ch.bafu.laerm-strassenlaerm_tag')],
      ['Baugrundklassen', geoAdmin(d, 'ch.bafu.gefahren-baugrundklassen')],
      ['Belastete Standorte (öV)', geoAdmin(d, 'ch.bav.kataster-belasteter-standorte-oev')],
    ];
    case 'zonen': return [['Bauzonen Schweiz', geoAdmin(d, 'ch.are.bauzonen')]];
    default: return [];
  }
}

function DataSection({ module, d, parts }: { module: ModuleKey; d: ParcelDetail; parts: ParcelPart[] | undefined }) {
  return (
    <Section module={module}>
      {module === 'gefahren' && (
        <dl className="parcel-facts">
          <dt>Lärmempfindlichkeit</dt>
          <dd>{d.noise_level ?? <span className="muted">nicht gefunden</span>}</dd>
          <dt>Weitere ÖREB</dt>
          <dd>{d.oereb_note ?? <span className="muted">nicht gefunden</span>}</dd>
        </dl>
      )}
      {parts === undefined && <p className="parcel-pending">Lädt …</p>}
      {parts?.map((p) => <Part key={p.key} p={p} canton={d.canton} title={parts.length > 1} />)}
      {parts && <SourceLinks links={links(module, d)} />}
    </Section>
  );
}

function Part({ p, canton, title }: { p: ParcelPart; canton: string; title: boolean }) {
  const me = useMe();
  return (
    <div className="parcel-part">
      {title && <h3>{p.name}</h3>}
      {p.status === 'laeuft' && <p className="parcel-pending" aria-live="polite">Wird abgefragt …</p>}
      {p.status === 'fehlt' && <p className="parcel-pending">Diese Daten sind noch nicht in Dossra.</p>}
      {p.status === 'kanton_aus' && <p className="parcel-pending">Für den Kanton {canton} liest Dossra diese Quelle nicht.</p>}
      {p.status === 'aus' && (
        <p className="parcel-pending">
          Diese Quelle ist ausgeschaltet.{isAdmin(me) && <> <Link to="/admin/funktionen/daten">Einschalten</Link></>}
        </p>
      )}
      {p.status === 'fehler' && <p className="parcel-pending">Abfrage nicht möglich: {p.error}</p>}
      {p.status === 'da' && p.items.length === 0 && (
        <p className="parcel-pending">Nicht gefunden{p.scope && ` (${p.scope})`}.</p>
      )}
      {p.items.length > 0 && (
        <ul className="parcel-hits">
          {p.items.map((x, i) => (
            <li key={i}>
              <div>
                {x.url?.startsWith('https://') ? <a href={x.url} target="_blank" rel="noreferrer">{x.title} ↗</a> : x.title}
                <span className="parcel-hit-detail">{[x.kind, x.summary].filter(Boolean).join(' · ')}</span>
              </div>
              {x.published && <span className="mono">{formatDate(x.published)}</span>}
            </li>
          ))}
        </ul>
      )}
      {p.scope && p.total > p.items.length && (
        <p className="parcel-source">Die neusten {p.items.length} von {swiss(p.total)}, {p.scope}.</p>
      )}
      {(p.status === 'da' || p.items.length > 0) && (
        <p className="parcel-source">{p.note ?? `Quelle: ${p.source}.`}{p.fetched_at && ` Stand ${formatDate(p.fetched_at)}.`}</p>
      )}
    </div>
  );
}

function SourceLinks({ links: list }: { links: [string, string][] }) {
  return (
    <p className="parcel-source">
      Offizielle Quelle:{' '}
      {list.map(([label, url], i) => (
        <span key={label}>{i > 0 && ', '}<a href={url} target="_blank" rel="noreferrer">{label} ↗</a></span>
      ))}
    </p>
  );
}

function Source({ d }: { d: ParcelDetail }) {
  return (
    <p className="parcel-source">
      Quelle: {d.source}{d.fetched_at ? `, Stand ${formatDate(d.fetched_at)}` : ''}. Recherchehilfe, keine verbindliche Auskunft.
    </p>
  );
}

/** map.geo.admin.ch with one layer switched on, at the parcel. */
function geoAdmin(d: ParcelDetail, layer: string): string {
  const at = d.e && d.n ? `&E=${Math.round(d.e)}&N=${Math.round(d.n)}&zoom=10` : '';
  return `https://map.geo.admin.ch/?lang=de&layers=${layer}${at}`;
}
