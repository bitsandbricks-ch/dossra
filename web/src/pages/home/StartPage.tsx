/**
 * Privat mode Start page (mock board "Idee 18: Privat-Modus"): Steuerordner, Rechnungen, Fristen on the left;
 * Fotos, Aufräumen and Mein Zuhause on the right. Everything comes from what Dossra already indexed; the tax card is
 * a reference, never tax advice. docs/privat.md.
 */
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { formatBytes, formatNumber } from '../../format';
import { previewUrl } from '../files/api';
import { getHome, getStart, setPaid, taxZipUrl, type Bill, type Cleanup, type Deadline, type HomeFacts, type OnThisDay, type Start, type TaxFolder } from './api';
import './home.css';

// ---- small building blocks, shared with the Steuern and Fristen pages -------------------------------------------

export function Card({ title, right, children, className = '' }: { title: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`home-card ${className}`}>
      <div className="home-card-head">
        <b>{title}</b>
        <span className="spacer" />
        {right}
      </div>
      {children}
    </section>
  );
}

export function Row({ icon, title, sub, right, to }: { icon: string; title: ReactNode; sub?: ReactNode; right?: ReactNode; to?: string }) {
  const body = (
    <>
      <span className="home-ico" aria-hidden>{icon}</span>
      <div className="home-row-text">
        <div className="home-row-title">{title}</div>
        {sub && <div className="home-row-sub">{sub}</div>}
      </div>
      {right !== undefined && <span className="home-row-right">{right}</span>}
    </>
  );
  return to ? <Link to={to} className="home-row">{body}</Link> : <div className="home-row">{body}</div>;
}

export const Badge = ({ ok, children }: { ok: boolean; children: ReactNode }) => (
  <span className={`home-badge ${ok ? 'ok' : 'warn'}`}>{children}</span>
);

/** "2026-12-31" -> "31.12." */
export const dayMonth = (iso: string) => `${iso.slice(8, 10)}.${iso.slice(5, 7)}.`;

/** 184.5 -> "184.50", 7258 -> "7'258.00" */
export const money = (v: number) => v.toLocaleString('de-CH', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).replace(/’/g, "'");

export const DEADLINE_ICON: Record<Deadline['kind'], string> = { ausweis: 'ID', vertrag: '✎', versicherung: '⛨', garantie: '⚙' };

// ---- the page -----------------------------------------------------------------------------------------------------

export function StartPage() {
  const [data, setData] = useState<Start | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => getStart().then(setData, (e: Error) => setError(e.message)), []);
  useEffect(() => {
    void load();
  }, [load]);

  if (error) {
    return (
      <div className="notice error">
        <span className="label">Start</span>
        <div>{error}</div>
      </div>
    );
  }
  if (!data) return <div className="home-start" aria-busy="true" />;

  return (
    <div className="home-start">
      <div className="home-col">
        <TaxCard tax={data.tax} />
        <div className="home-pair">
          <BillsCard bills={data.bills} onChange={load} />
          <DeadlinesCard deadlines={data.deadlines} />
        </div>
      </div>
      <div className="home-side">
        <PhotosCard photos={data.photos} />
        <CleanupCard cleanup={data.cleanup} />
        <HomeCard />
      </div>
    </div>
  );
}

export function TaxCard({ tax, full = false }: { tax: TaxFolder; full?: boolean }) {
  const bars = tax.total ? Math.round((tax.ready / tax.total) * 3) : 0;
  const where = [tax.canton && `Kanton ${tax.canton}`, tax.deadline && `Abgabe bis ${tax.deadline}`].filter(Boolean).join(' · ');
  return (
    <section className="home-card tax" aria-label={`Steuerordner ${tax.year}`}>
      <div className="home-card-head">
        <b>{full ? `Steuerordner ${tax.year}` : <Link to="/steuern" style={{ color: 'inherit', textDecoration: 'none' }}>Steuerordner {tax.year}</Link>}</b>
        {where && <span className="sub">{where}</span>}
        <span className="spacer" />
        <span className="home-bars" title={`${tax.ready} von ${tax.total} bereit`} aria-hidden>
          {[6, 9, 12].map((h, i) => <span key={h} className={i < bars ? 'on' : ''} style={{ height: h }} />)}
        </span>
        <span className="ready">{tax.ready} von {tax.total} bereit</span>
      </div>
      {tax.items.map((it) => (
        <Row key={it.id} icon="§" title={it.label} sub={it.detail || undefined}
          to={it.files.length ? `/dateien/${it.files[0].id}` : `/suche?q=${encodeURIComponent(it.query)}`}
          right={<Badge ok={it.status === 'gefunden'}>{it.status === 'fehlt' ? 'fehlt noch' : it.status === 'teilweise' ? `${it.found} von ${it.expected}` : 'gefunden'}</Badge>} />
      ))}
      <div className="home-note">
        {tax.note && <>{tax.note} </>}
        {tax.links.map((l, i) => (
          <span key={l.href}>{i > 0 && ' · '}<a href={l.href} target="_blank" rel="noreferrer">{l.label}</a></span>
        ))}
        {!tax.links.some((l) => l.label.startsWith('Wegleitung')) && <> · Wegleitung: Steuerverwaltung deines Kantons</>}
      </div>
      <div className="home-actions">
        <a className="primary-button" href={taxZipUrl} download>Alles als ZIP für die Steuererklärung</a>
        <span className="hint">Nachschlagen, keine Steuerberatung.</span>
      </div>
    </section>
  );
}

export function billLine(b: Bill): string {
  const when = b.paid ? `bezahlt ${dayMonth(b.paid)}` : b.due ? `fällig ${dayMonth(b.due)}` : 'ohne Fälligkeit';
  return b.amount != null ? `${when} · ${money(b.amount)} ${b.currency}` : when;
}

export function PaidButton({ bill, onChange }: { bill: Bill; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const toggle = () => {
    setBusy(true);
    setPaid(bill.id, !bill.paid).then(onChange).finally(() => setBusy(false));
  };
  return (
    <button type="button" className={`home-badge ${bill.paid ? 'ok' : 'warn'}`} onClick={toggle} disabled={busy}
      title={bill.paid ? 'Wieder als offen markieren' : 'Als bezahlt markieren'}
      aria-label={`${bill.creditor}: ${bill.paid ? 'bezahlt, wieder als offen markieren' : 'offen, als bezahlt markieren'}`}>
      {bill.paid ? 'bezahlt' : 'offen'}
    </button>
  );
}

function BillsCard({ bills, onChange }: { bills: Bill[]; onChange: () => void }) {
  return (
    <Card title="Rechnungen">
      {bills.length === 0 && <div className="home-empty">Noch keine QR-Rechnungen gefunden.</div>}
      {bills.map((b) => (
        <div className="home-row" key={b.id}>
          <span className="home-ico" aria-hidden>QR</span>
          <div className="home-row-text">
            <div className="home-row-title"><Link to={`/dateien/${b.id}`} style={{ color: 'inherit', textDecoration: 'none' }}>{b.creditor}</Link></div>
            <div className="home-row-sub">{billLine(b)}</div>
          </div>
          <span className="home-row-right"><PaidButton bill={b} onChange={onChange} /></span>
        </div>
      ))}
      <div className="home-foot">Aus QR-Rechnungen gelesen. "Bezahlt" setzt du selbst.</div>
    </Card>
  );
}

function DeadlinesCard({ deadlines }: { deadlines: Deadline[] }) {
  return (
    <Card title={<Link to="/fristen" style={{ color: 'inherit', textDecoration: 'none' }}>Fristen</Link>}>
      {deadlines.length === 0 && <div className="home-empty">Keine Fristen eingetragen. <Link to="/fristen">Frist eintragen</Link></div>}
      {deadlines.map((d) => (
        <Row key={d.id} icon={DEADLINE_ICON[d.kind]} title={d.title} sub={d.detail} right={d.until}
          to={d.document_id ? `/dateien/${d.document_id}` : undefined} />
      ))}
    </Card>
  );
}

function PhotosCard({ photos }: { photos: OnThisDay | null }) {
  return (
    <Card title="Fotos">
      {photos ? (
        <>
          <div className="home-photos">
            {photos.photos.map((p) => (
              <Link key={p.id} to={`/dateien/${p.id}`} aria-label={p.name}>
                <img src={previewUrl(p.id)} alt="" loading="lazy" />
              </Link>
            ))}
          </div>
          <div className="home-photo-text">
            Heute vor {photos.years} {photos.years === 1 ? 'Jahr' : 'Jahren'}: {photos.label} · {formatNumber(photos.count)} {photos.count === 1 ? 'Foto' : 'Fotos'}
          </div>
        </>
      ) : (
        <div className="home-empty">Keine Fotos von diesem Tag in früheren Jahren.</div>
      )}
    </Card>
  );
}

function CleanupCard({ cleanup }: { cleanup: Cleanup }) {
  const b = cleanup.backups.largest;
  return (
    <Card title="Aufräumen">
      <Row icon="⧉" title="Doppelte Dateien" right={cleanup.duplicates.groups ? formatBytes(cleanup.duplicates.bytes) : 'keine'} />
      <Row icon="▭" title="Bildschirmfotos älter als 1 Jahr"
        right={cleanup.screenshots.count ? `${formatNumber(cleanup.screenshots.count)} · ${formatBytes(cleanup.screenshots.bytes)}` : 'keine'} />
      <Row icon="⟲" title="Alte Backups" right={b ? `${b.name} · ${formatBytes(b.bytes)}` : 'keine'} />
      <Link className="home-link" to="/dateien">Was liegt auf meinem NAS?</Link>
    </Card>
  );
}

const HOME_ICON: Record<string, string> = { solar: '☀', radon: '☢', gefahren: '≋', laerm: '♪' };

function HomeCard() {
  const [facts, setFacts] = useState<HomeFacts | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    getHome().then(setFacts, (e: Error) => setError(e.message));
  }, []);
  return (
    <Card title="Mein Zuhause" right={<span className="right">aus Modul Schweiz</span>}>
      {error && <div className="home-empty">{error}</div>}
      {facts?.note && <div className="home-empty">{facts.note}</div>}
      {facts && !facts.note && !facts.found && <div className="home-empty">Adresse nicht gefunden: {facts.address}</div>}
      {facts?.facts.map((f) => (
        <div className="home-row" key={f.key} title={`Quelle: ${f.source}`}>
          <span className="home-ico" aria-hidden>{HOME_ICON[f.key] ?? '·'}</span>
          <div className="home-row-text"><div className="home-row-title">{f.label}</div></div>
          <a className="home-row-right" href={f.map} target="_blank" rel="noreferrer" style={{ color: 'inherit', textDecoration: 'none' }}>{f.value}</a>
        </div>
      ))}
    </Card>
  );
}
