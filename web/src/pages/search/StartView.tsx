/**
 * Start page (board "Start", Idee 3): the search page with nothing typed. Recent searches (kept in this browser),
 * recently opened files, saved searches with their new files, Meldungen, the person's projects and search tips.
 * Everything from the server is counted with the person's own NAS groups (backend modules/start.py).
 */
import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { startPage, withParams, type StartData } from '../../api';
import { useFeatures } from '../../features';
import { formatNumber, formatWhen, queryTokens } from '../../format';
import { recentInfo, recentSearches } from '../../shell/TypeAhead';
import { fileHref } from '../files/api';
import { Card, Row } from '../home/StartPage';
import { markSeen } from '../saved/api';
import { scopeText, searchHref } from '../saved/scope';
import './start.css';

const RECENT_MAX = 4;

/** "Guten Morgen" before 11, "Guten Abend" from 18. */
export function greeting(now: Date): string {
  const h = now.getHours();
  return h < 11 ? 'Guten Morgen' : h < 18 ? 'Guten Tag' : 'Guten Abend';
}

function QueryText({ q }: { q: string }) {
  return <>{queryTokens(q).map((t, i) => (t.op ? <span key={i} className="op">{t.text}</span> : <span key={i}>{t.text}</span>))}</>;
}

/** "in 42 Projekten", "in 3 Aufträgen", "in 5 Mandanten". */
export const dative = (plural: string) => (plural.endsWith('n') ? plural : `${plural}n`);

const ALERT_KIND: Record<string, string> = { norm_replaced: 'Normen', watch_changed: 'Seiten' };

export function StartView({ onSearch }: { onSearch: (q: string) => void }) {
  const [data, setData] = useState<StartData | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    startPage().then(setData, () => setFailed(true));
  }, []);
  const { areas, labels } = useFeatures();
  const now = new Date();
  const recent = recentSearches().slice(0, RECENT_MAX);
  const info = recentInfo();

  const day = now.toLocaleDateString('de-CH', { weekday: 'long', day: 'numeric', month: 'long' });
  const counts = data
    ? `${formatNumber(data.files)} Dateien${areas.projects ? ` in ${formatNumber(data.projects_total)} ${data.projects_total === 1 ? labels.project : dative(labels.projects)}` : ''} durchsuchbar`
    : null;

  return (
    <div className="start-page fade">
      <div className="start-hello">
        <h1>{greeting(now)}{data?.name ? `, ${data.name}` : ''}</h1>
        <span>{day}{counts && <> · {counts}</>}</span>
      </div>
      {failed && <div className="notice error"><span className="label">Start</span><div>Die Startseite lädt gerade nicht. Die Suche oben geht trotzdem.</div></div>}
      <div className="start-grid">
        <Card title="Zuletzt gesucht" className="start-searched">
          {recent.length === 0 && <div className="home-empty">Noch keine Suchen auf diesem Computer.</div>}
          {recent.map((q) => {
            const it = info[q];
            const sub = [it ? formatWhen(it.at, now) : null, it?.hits !== undefined ? `${formatNumber(it.hits)} Treffer` : null].filter(Boolean).join(' · ');
            return <Row key={q} icon="↺" title={<QueryText q={q} />} sub={sub || undefined} right="Wiederholen" to={withParams('/', { q })} />;
          })}
        </Card>

        <Card title="Zuletzt geöffnet" className="start-opened">
          {data && data.opened.length === 0 && <div className="home-empty">Noch keine Datei geöffnet.</div>}
          {data?.opened.map((f) => (
            <Row key={f.id} icon={f.ext.toUpperCase().slice(0, 4) || '–'} title={f.title || f.name}
              sub={[f.project?.number, f.folder].filter(Boolean).join(' · ') || undefined}
              right={formatWhen(f.opened, now)} to={fileHref(f.id)} />
          ))}
        </Card>

        <div className="start-side">
          <Card title="Gemerkte Suchen" right={<Link to="/gespeichert" className="home-link">Verwalten</Link>}>
            {data && data.saved.length === 0 && <div className="home-empty">Noch keine gemerkten Suchen. Wähl bei einer Suche «Suche speichern».</div>}
            {data?.saved.map((x) => (
              <SavedRow key={x.id} id={x.id} to={searchHref(x)} icon="★" title={x.name} sub={scopeText(x)}
                right={x.new ? <span className="start-new">{formatNumber(x.new)} neu</span> : undefined} />
            ))}
          </Card>

          <News data={data} norms={areas.norms} />
        </div>

        {areas.projects && (
          <Card title={`Meine ${labels.projects}`} className="start-projects" right={<Link to="/projekte" className="home-link">Alle {labels.projects}</Link>}>
            {data && data.projects.length === 0 && <div className="home-empty">Noch keine aktiven {labels.projects}.</div>}
            <div className="start-tiles">
              {data?.projects.map((p) => (
                <Link key={p.id} to={`/projekte/${encodeURIComponent(p.id)}`} className="start-tile"
                  aria-label={`${p.number} ${p.name}${p.phase ? `, ${p.phase}` : ''}, ${newFiles(p.new)}`}>
                  <span className="pnr">{p.number}</span>
                  <b>{p.name}</b>
                  <span className="phase">{p.phase ?? ' '}</span>
                  <span className={p.new ? 'new' : 'none'}>{newFiles(p.new)}</span>
                </Link>
              ))}
            </div>
          </Card>
        )}

        <Card title="Suchtipps" className="start-tips">
          <div className="start-chips">
            {tips(data, areas.projects).map((t) => (
              <button key={t} type="button" className="start-chip" onClick={() => onSearch(t)}>{t}</button>
            ))}
          </div>
          <div className="home-foot">Jeder Treffer nennt Dokument und Seite. Dossra ist eine Recherchehilfe, keine Prüfung.</div>
        </Card>
      </div>
    </div>
  );
}

const newFiles = (n: number) => (n ? `${formatNumber(n)} neue ${n === 1 ? 'Datei' : 'Dateien'}` : 'keine neuen');

function tips(data: StartData | null, projects: boolean): string[] {
  const out = ['"genaue Phrase"', 'Holz*', 'Holz NICHT Fenster'];
  if (projects) out.push(`projekt:${data?.projects[0]?.number ?? '2401'}`);
  out.push('typ:ifc', `jahr:${new Date().getFullYear()}`);
  return out;
}

/** A saved search: opening it starts its "neu" count again. */
function SavedRow({ id, to, ...row }: { id: string; to: string; icon: string; title: ReactNode; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div onClickCapture={() => void markSeen(id)}>
      <Row {...row} to={to} />
    </div>
  );
}

function News({ data, norms }: { data: StartData | null; norms: boolean }) {
  if (!data) return <Card title="Meldungen"><div className="home-empty">Lädt …</div></Card>;
  const n = data.news;
  const alerts = norms ? n.alerts : [];
  const count = alerts.length + (n.new_files ? 1 : 0) + (n.scans_without_text ? 1 : 0);
  return (
    <Card title="Meldungen" right={count > 0 ? <span className="start-count">{count}</span> : undefined}>
      {count === 0 && <div className="home-empty">Nichts Neues.</div>}
      {alerts.map((a) => (
        <Row key={a.id} icon="!" title={a.title} right={ALERT_KIND[a.kind] ?? 'Meldung'} to="/meldungen" />
      ))}
      {n.new_files > 0 && (
        <Row icon="+" title={`${formatNumber(n.new_files)} neue ${n.new_files === 1 ? 'Datei' : 'Dateien'} im Archiv`}
          sub={n.new_in_mine ? `davon ${formatNumber(n.new_in_mine)} in deinen Projekten` : undefined}
          right="diese Woche" to={withParams('/', { q: '*', sort: 'neu' })} />
      )}
      {n.scans_without_text > 0 && n.first_scan && (
        <Row icon="OCR" title={`${formatNumber(n.scans_without_text)} ${n.scans_without_text === 1 ? 'Scan' : 'Scans'} ohne lesbaren Text`}
          sub={n.scan_folders.join(', ') || undefined} right="prüfen" to={fileHref(n.first_scan)} />
      )}
    </Card>
  );
}
