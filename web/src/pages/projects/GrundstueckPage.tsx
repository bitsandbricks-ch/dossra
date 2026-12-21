/**
 * Grundstück tab of a project (board "Idee 15: Grundstück und Baudaten im Projekt"): map, parcel and zone,
 * ÖREB summary with the official extract, building and surroundings, Baudaten.
 *
 * Everything comes from free public sources. The server fetches it once (job "site.fetch") and keeps it with its
 * date; this page only reads what is stored and polls while a fetch runs. A value nobody found says
 * "nicht gefunden": nothing is guessed. The ÖREB summary is a research aid; the PDF extract is the official one.
 */
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { formatDate, formatNumber } from '../../format';
import { NotFoundPage } from '../NotFoundPage';
import {
  fetchOerebPdf, getProject, getSite, oerebPdfUrl, refreshSite, siteMapUrl, type ProjectDetail, type SiteData,
  type SiteInfo,
} from './api';
import { ProjectTabs } from './ProjectTabs';
import './grundstueck.css';

const MAP_LABEL: Record<string, string> = { zonen: 'Zonen', luftbild: 'Luftbild', laerm: 'Lärm', gefahren: 'Gefahren' };
const POLL_MS = 3000;
const NOT_FOUND = 'nicht gefunden';

export function GrundstueckPage() {
  const { id = '' } = useParams();
  const [p, setP] = useState<ProjectDetail | null | undefined>(undefined);
  const [site, setSite] = useState<SiteInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getProject(id).then(setP, () => setP(null));
  }, [id]);

  const load = useCallback(() => {
    getSite(id).then(setSite, (e) => setError(e instanceof ApiError ? e.message : 'Die Grundstücksdaten konnten nicht geladen werden.'));
  }, [id]);
  useEffect(load, [load]);

  // While the server fetches, ask again every few seconds.
  useEffect(() => {
    if (site?.status !== 'laeuft') return undefined;
    const t = window.setTimeout(load, POLL_MS);
    return () => window.clearTimeout(t);
  }, [site, load]);

  const act = (fn: () => Promise<SiteInfo>) => async () => {
    setError(null);
    setBusy(true);
    try {
      setSite(await fn());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das ging nicht. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
    }
  };

  if (p === undefined) return <div className="label">Lädt …</div>;
  if (p === null) return <NotFoundPage />;

  // The type has no Grundstück part (e.g. Tech): the server answers 404, so say why instead of showing that error.
  const hasPart = p.type_info.parts.includes('grundstueck');
  const address = [p.address, p.municipality].filter(Boolean).join(', ');
  return (
    <div className="gs">
      <div className="gs-head">
        <span className="gs-nr">{p.number}</span>
        <h1>{p.name}</h1>
        {address && <span className="gs-addr">{address}</span>}
        <span style={{ flex: 1 }} />
        <ProjectTabs projectId={p.id} parts={p.type_info.parts} />
      </div>

      {!hasPart && (
        <div className="notice">
          <b>Kein Grundstück</b>
          <span>Projekte vom Typ {p.type_info.label} haben keinen Grundstück-Reiter. Den Typ änderst du unter «Bearbeiten».</span>
        </div>
      )}

      {hasPart && error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}

      {hasPart && site && !site.writable && site.data && (
        <div className="warn-note" role="status">
          Modul {p.type_info.label} abgelaufen: die Grundstücksdaten bleiben lesbar, neu abrufen geht nicht mehr.
        </div>
      )}

      {hasPart && site && <Body projectId={p.id} site={site} busy={busy} onRefresh={act(() => refreshSite(p.id))} onPdf={act(() => fetchOerebPdf(p.id))} />}
    </div>
  );
}

function Body({ projectId, site, busy, onRefresh, onPdf }: { projectId: string; site: SiteInfo; busy: boolean; onRefresh: () => void; onPdf: () => void }) {
  if (site.status === 'keine_adresse')
    return (
      <div className="notice">
        <b>Keine Adresse</b>
        <span>Trag beim Projekt unter «Bearbeiten» eine Adresse oder ein E-GRID ein. Dann holt Dossra die Grundstücksdaten.</span>
      </div>
    );
  if (site.status === 'modul_aus')
    return (
      <div className="notice">
        <b>Modul abgelaufen</b>
        <span>Für diesen Projekttyp ruft Dossra keine Grundstücksdaten mehr ab. Was schon geholt war, bleibt lesbar.</span>
      </div>
    );
  if (site.status === 'aus')
    return (
      <div className="notice">
        <b>Externe Abfragen sind ausgeschaltet</b>
        <span>Diese Installation fragt keine öffentlichen Dienste ab (DOSSRA_OUTBOUND_ENABLED=false).</span>
      </div>
    );
  if (site.status === 'fehler' && !site.data)
    return (
      <div className="notice error">
        <b>Grundstück nicht gefunden</b>
        <span>
          {site.error ?? 'Unbekannter Fehler'} (gesucht: {site.query}). Prüf die Adresse beim Projekt oder trag das E-GRID ein.
        </span>
        {site.writable && (
          <div>
            <button type="button" className="open-button" onClick={onRefresh} disabled={busy}>
              Nochmals versuchen
            </button>
          </div>
        )}
      </div>
    );
  if (!site.data)
    return (
      <div className="notice" aria-live="polite">
        <b>Grundstücksdaten werden geholt …</b>
        <span>Adresse: {site.query}. Das dauert meist weniger als eine Minute.</span>
      </div>
    );

  const d = site.data;
  const stand = formatDate(site.fetched_at);
  const canton = d.parcel.canton ?? '';
  return (
    <>
      <div className="gs-cols">
        <div className="gs-left">
          <MapCard projectId={projectId} d={d} stamp={site.fetched_at} />
          <Card title="Gebäude und Umgebung" source="Quelle: geo.admin.ch: GWR (BFS), Baugrundklassen (BAFU), sonnendach.ch (BFE), swissALTI3D. Lärm und Gefahren nur als Karte (BAFU).">
            <Grid>
              <Row label="Gebäude (GWR)">{buildingText(d)}</Row>
              <Row label="Heizung">{d.buildings[0]?.heating ?? NOT_FOUND}</Row>
              <Row label="Naturgefahren">
                <span className="gs-muted">auf der Karte «Gefahren» (Oberflächenabfluss)</span>
              </Row>
              <Row label="Strassenlärm">
                <span className="gs-muted">auf der Karte «Lärm»</span>
              </Row>
              <Row label="Erdbeben">{d.ground_class ? `Baugrundklasse ${d.ground_class} (SIA 261)` : NOT_FOUND}</Row>
              <Row label="Solarpotenzial">
                {d.solar ? `Dach: ${d.solar.label}${d.solar.mwh ? `, ${String(d.solar.mwh).replace('.', ',')} MWh/Jahr` : ''}` : NOT_FOUND}
              </Row>
              <Row label="Höhe">{d.height != null ? `Terrain ${formatNumber(Math.round(d.height))} m ü. M.` : NOT_FOUND}</Row>
            </Grid>
          </Card>
        </div>

        <div className="gs-right">
          <Card title="Grundstück" source={`Quelle: ${d.zone.source ? `${d.zone.source}${canton ? ` ${canton}` : ''}, ` : ''}amtliche Vermessung, Stand ${stand}`}>
            <Grid>
              <Row label="Parzelle">{d.parcel.number ? `${d.parcel.number}${d.parcel.municipality ? `, ${d.parcel.municipality} ${canton}` : ''}` : NOT_FOUND}</Row>
              <Row label="E-GRID">{d.parcel.egrid ? formatEgrid(d.parcel.egrid) : NOT_FOUND}</Row>
              <Row label="Fläche">{d.parcel.area != null ? `${formatNumber(d.parcel.area)} m²` : NOT_FOUND}</Row>
              <Row label="Zone">{zoneText(d)}</Row>
              <Row label="Ausnützung">
                <Reglement d={d} />
              </Row>
              <Row label="Höhe">
                <Reglement d={d} />
              </Row>
            </Grid>
          </Card>

          <Oereb projectId={projectId} site={site} busy={busy} onPdf={onPdf} />

          <section className="card gs-card">
            <div className="gs-title">Baudaten</div>
            {site.baudaten.map((b) => (
              <div key={b.title} className="gs-bau">
                <span className="gs-bau-icon" aria-hidden="true">
                  {b.icon}
                </span>
                <a href={b.url} target="_blank" rel="noreferrer" className="gs-bau-title">
                  {b.title}
                </a>
                <span className="gs-bau-detail">{b.detail}</span>
              </div>
            ))}
            <div className="gs-source" style={{ fontSize: 12 }}>
              Werte gehen mit Datum in die Suche: <SearchHints site={site} />
            </div>
          </section>
        </div>
      </div>

      {d.notes.length > 0 && (
        <div className="warn-note">
          <b>Nicht alle Quellen haben geantwortet.</b> {d.notes.join(' · ')}
        </div>
      )}

      <div className="gs-foot">
        Alles aus freien Quellen, beim ersten Öffnen geholt und mit Stand {stand} gespeichert. Nur Adresse und Koordinaten verlassen das Büro.
        Angaben ohne Gewähr; eine Recherchehilfe, keine Prüfung.{' '}
        {site.writable && (
          <button type="button" className="gs-link" onClick={onRefresh} disabled={busy || site.status === 'laeuft'}>
            {site.status === 'laeuft' ? 'Wird aktualisiert …' : 'Jetzt aktualisieren'}
          </button>
        )}
      </div>
    </>
  );
}

function buildingText(d: SiteData): string {
  const b = d.buildings[0];
  if (!b) return NOT_FOUND;
  const parts = [`EGID ${groupDigits(b.egid)}`];
  if (b.year) parts.push(`Baujahr ${b.year}`);
  if (b.flats) parts.push(`${b.flats} ${b.flats === 1 ? 'Wohnung' : 'Wohnungen'}`);
  else if (b.category) parts.push(b.category);
  const more = d.buildings.length - 1;
  return parts.join(' · ') + (more > 0 ? ` (+${more} ${more === 1 ? 'weiteres Gebäude' : 'weitere Gebäude'})` : '');
}

/** 190123456 -> "190 123 456" (as the GWR prints it). */
export function groupDigits(n: string): string {
  return /^\d+$/.test(n) ? n.replace(/\B(?=(\d{3})+(?!\d))/g, ' ') : n;
}

/** CH123456789012 -> "CH 1234 5678 9012" (as on the ÖREB extract). */
export function formatEgrid(egrid: string): string {
  const m = /^CH(\d+)$/.exec(egrid.replace(/\s/g, ''));
  return m ? `CH ${m[1].replace(/(\d{4})(?=\d)/g, '$1 ')}` : egrid;
}

function zoneText(d: SiteData): string {
  const { code, label } = d.zone;
  if (!code && !label) return NOT_FOUND;
  const clean = label && code ? label.replace(` (${code})`, '') : label;
  return [code, clean].filter(Boolean).join(' · ');
}

/** Ausnützung and height are set in the municipality's building rules, not in the ÖREB data: link the rules. */
function Reglement({ d }: { d: SiteData }) {
  const doc = d.zone.documents[0];
  if (!doc) return <span className="gs-muted">{NOT_FOUND}</span>;
  return (
    <span className="gs-muted">
      siehe{' '}
      <a href={doc.url} target="_blank" rel="noreferrer">
        {doc.title}
      </a>
    </span>
  );
}

function SearchHints({ site }: { site: SiteInfo }) {
  const s = site.search;
  const hints = [s?.zone && `zone:${s.zone}`, s?.es && `es:${s.es}`, s?.egrid && `egrid:${s.egrid}`].filter(Boolean) as string[];
  if (hints.length === 0) return <span className="mono">zone:W3</span>;
  return (
    <>
      {hints.map((h, i) => (
        <span key={h}>
          {i > 0 && ', '}
          <span className="mono">{h}</span>
        </span>
      ))}
      .
    </>
  );
}

function MapCard({ projectId, d, stamp }: { projectId: string; d: SiteData; stamp: string | null }) {
  const layers = d.map?.layers ?? [];
  const [layer, setLayer] = useState(layers[0] ?? 'zonen');
  const bbox = d.map?.bbox;
  const ring = d.parcel.polygon;
  const label = ring && bbox ? centre(ring) : null;
  return (
    <section className="card gs-map-card">
      <div className="gs-map">
        {layers.length > 0 ? (
          <img src={siteMapUrl(projectId, layer, stamp)} alt={`Karte ${MAP_LABEL[layer] ?? layer} um das Grundstück`} />
        ) : (
          <div className="gs-map-empty">Keine Karte erhalten</div>
        )}
        {bbox && ring && (
          // Same box as the picture (LV95, north up): x = E, y = -N.
          <svg viewBox={`${bbox[0]} ${-bbox[3]} ${bbox[2] - bbox[0]} ${bbox[3] - bbox[1]}`} preserveAspectRatio="xMidYMid slice" aria-hidden="true">
            <polygon points={ring.map(([x, y]) => `${x},${-y}`).join(' ')} fill="rgba(45,90,61,.14)" stroke="#2d5a3d" strokeWidth={2} vectorEffect="non-scaling-stroke" />
            {label && d.parcel.number && (
              <text x={label[0]} y={-label[1]} textAnchor="middle" dominantBaseline="middle" className="gs-map-nr">
                {d.parcel.number}
              </text>
            )}
          </svg>
        )}
        {layers.length > 0 && (
          <div className="gs-map-layers" role="group" aria-label="Kartenebene">
            {layers.map((l) => (
              <button key={l} type="button" aria-pressed={l === layer} onClick={() => setLayer(l)}>
                {MAP_LABEL[l] ?? l}
              </button>
            ))}
          </div>
        )}
        <span className="gs-map-credit">{d.map?.credits[layer] ?? '© swisstopo'}</span>
      </div>
    </section>
  );
}

function centre(ring: number[][]): [number, number] {
  const xs = ring.map((p) => p[0]);
  const ys = ring.map((p) => p[1]);
  return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
}

function Oereb({ projectId, site, busy, onPdf }: { projectId: string; site: SiteInfo; busy: boolean; onPdf: () => void }) {
  const o = site.data?.oereb;
  const canton = site.data?.parcel.canton ?? '';
  const affected = o?.themes.filter((t) => t.affected) ?? [];
  const other = o?.themes.filter((t) => !t.affected) ?? [];
  const shownOther = other.slice(0, Math.max(0, 5 - affected.length));
  return (
    <section className="card gs-card">
      <div className="gs-title">ÖREB-Kataster</div>
      {!o && <div className="gs-muted" style={{ fontSize: 13.5 }}>Kein ÖREB-Auszug erhalten ({NOT_FOUND}).</div>}
      {affected.map((t) => (
        <div key={t.code} className="gs-theme">
          <span className="gs-dot on" />
          <span className="gs-theme-name">{t.name}</span>
          <span className="gs-theme-val">{themeValue(t.code, t.summary, site)}</span>
        </div>
      ))}
      {shownOther.map((t) => (
        <div key={t.code} className="gs-theme">
          <span className="gs-dot" />
          <span className="gs-theme-name">{t.name}</span>
          <span className="gs-theme-val">nicht betroffen</span>
        </div>
      ))}
      {other.length > shownOther.length && (
        <div className="gs-theme gs-muted">
          <span className="gs-dot" />
          <span className="gs-theme-name">{other.length - shownOther.length} weitere Themen</span>
          <span className="gs-theme-val">nicht betroffen</span>
        </div>
      )}
      {o && (
        <div className="gs-pdf">
          {site.oereb_pdf ? (
            <>
              <a className="open-button" href={oerebPdfUrl(projectId)} download={site.oereb_pdf.name}>
                Auszug vom {formatDate(site.oereb_pdf.at)} öffnen
              </a>
              {site.writable && (
                <button type="button" className="open-button" onClick={onPdf} disabled={busy}>
                  Neu holen
                </button>
              )}
            </>
          ) : (
            site.writable && (
              <button type="button" className="open-button" onClick={onPdf} disabled={busy}>
                {busy ? 'Auszug wird geholt …' : 'Amtlichen Auszug als PDF ablegen'}
              </button>
            )
          )}
        </div>
      )}
      <div className="gs-source">
        Quelle: ÖREB-Kataster{canton ? ` ${canton}` : ''}. Angaben ohne Gewähr, massgebend ist der amtliche Auszug.
        {site.oereb_pdf && ' Der Auszug liegt in Dossra beim Projekt.'}
      </div>
    </section>
  );
}

function themeValue(code: string, summary: string | undefined, site: SiteInfo): string {
  if (code.startsWith('ch.Nutzungsplanung') && site.search?.zone) return `betroffen: ${site.search.zone}`;
  if (code.startsWith('ch.Laermempfindlichkeitsstufen') && site.search?.es) return `ES ${site.search.es}`;
  return summary && summary.length < 40 ? summary : 'betroffen';
}

function Card({ title, source, children }: { title: string; source?: string; children: ReactNode }) {
  return (
    <section className="card gs-card">
      <div className="gs-title">{title}</div>
      {children}
      {source && <div className="gs-source">{source}</div>}
    </section>
  );
}

function Grid({ children }: { children: ReactNode }) {
  return <div className="gs-grid">{children}</div>;
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  const missing = children === NOT_FOUND;
  return (
    <>
      <span className="gs-key">{label}</span>
      <span className={missing ? 'gs-muted' : undefined}>{children}</span>
    </>
  );
}
