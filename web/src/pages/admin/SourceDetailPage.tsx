/**
 * /admin/quellen/:id: one source (board "Idee 24b"). The form in sections on the left (Verbindung, Lesen, Wer sieht was
 * with the folder rules, Öffnen auf dem Mac), the state, the last runs and further actions on the right. A failed last
 * run is said in plain words at the top, with what to do.
 */
import { Autocomplete, TagsInput, TextInput } from '@mantine/core';
import { useEffect, useState, type ReactNode } from 'react';
import { Link, NavLink, useNavigate, useParams } from 'react-router-dom';
import { formatAgo, formatNumber } from '../../format';
import { NotFoundPage } from '../NotFoundPage';
import {
  deleteRule, getSource, listGroups, listProviders, listRules, putRule, sourceErrors, sourceFolders, syncSource, testSource,
  updateSource, type CheckResult, type Provider, type Rule, type SourceDetail,
} from './api';
import { AdminTabs, CheckLine, ErrorBox, Loading, useLoad } from './common';
import { DuplicateDialog } from './DuplicateDialog';
import { formatInterval } from './settingsForm';
import { SourceForm } from './SourceForm';
import { RemoveDialog, StateChip, STATE_TONE } from './SourcesPage';

interface FrameContext {
  source: SourceDetail;
  provider: Provider | undefined;
  /** Read the source again, e.g. after saving. */
  reload: () => void;
  /** Show a line under the head ("Gespeichert.", "Lesen gestartet …"). */
  say: (text: string) => void;
}

/**
 * Head of a source's pages: name, chips, the main actions, a note when the last run failed, and the tabs «Inhalt»
 * (board "Idee 5") and «Einstellungen» (board "Idee 24b"). The tab's content comes from `children`.
 */
export function SourceFrame({ id, children }: { id: string; tab: 'inhalt' | 'einstellungen'; children: (ctx: FrameContext) => ReactNode }) {
  const detail = useLoad(() => getSource(id), [id]);
  const providers = useLoad(listProviders);
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [copying, setCopying] = useState(false);
  const navigate = useNavigate();

  if (detail.error?.includes('nicht gefunden')) return <NotFoundPage />;
  if (detail.error || providers.error) return (<><AdminTabs /><ErrorBox message={detail.error ?? providers.error} /></>);
  if (!detail.data || !providers.data) return (<><AdminTabs /><Loading /></>);
  const source = detail.data;
  const provider = providers.data.find((p) => p.id === source.provider_id);

  async function test() {
    setCheck(null);
    try {
      setCheck(await testSource(source.id));
    } catch (e) {
      setCheck({ ok: false, detail: (e as Error).message });
    }
    detail.reload();
  }

  async function sync() {
    try {
      const r = await syncSource(source.id);
      setMessage(r.queued ? 'Lesen gestartet. Den Fortschritt siehst du unter Aufgaben.' : 'Läuft schon.');
    } catch (e) {
      setMessage((e as Error).message);
    }
    detail.reload();
  }

  return (
    <>
      <AdminTabs />
      <Link to="/admin/quellen" className="ms-back">‹ Datenquellen</Link>
      <div className="ms-head src-head-row">
        <h2>{source.name}</h2>
        <span className="mod-chip tone-blue">{source.provider}</span>
        <span className={`mod-chip tone-${STATE_TONE[source.state_state]}`}>{source.state_text}</span>
        <span className="src-head-actions">
          <button type="button" className="open-button" onClick={test}>Verbindung testen</button>
          <button type="button" className="open-button" onClick={() => setCopying(true)}>Duplizieren</button>
          <button type="button" className="primary-button" onClick={sync} disabled={!source.enabled}>Jetzt lesen</button>
        </span>
      </div>
      <CheckLine result={check} />
      {message && <div role="status" className="src-message">{message}</div>}
      {source.state_state === 'error' && (
        <div className="warn-note src-warn">
          <b>Letzter Lauf fehlgeschlagen</b>
          <span>{source.state_hint ?? source.state_text}</span>
          <Link to="/admin/aufgaben">Protokoll ›</Link>
        </div>
      )}
      <nav className="src-tabs" aria-label="Quelle">
        <NavLink to={`/admin/quellen/${source.id}`} end>Inhalt</NavLink>
        <NavLink to={`/admin/quellen/${source.id}/einstellungen`}>Einstellungen</NavLink>
      </nav>
      {children({ source, provider, reload: detail.reload, say: setMessage })}
      <DuplicateDialog source={copying ? source : null} provider={provider} onClose={() => setCopying(false)}
        onDone={(copy) => {
          setCopying(false);
          navigate(`/admin/quellen/${copy.id}/einstellungen`);
        }} />
    </>
  );
}

/** /admin/quellen/:id/einstellungen (board "Idee 24b"): the form in sections, the state and last runs on the right. */
export function SourceDetailPage() {
  const { id = '' } = useParams();
  return <SourceFrame id={id} tab="einstellungen">{(ctx) => <Settings {...ctx} />}</SourceFrame>;
}

function Settings({ source, provider, reload, say }: FrameContext) {
  const groups = useLoad(listGroups);
  const [removing, setRemoving] = useState(false);
  const [copying, setCopying] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const navigate = useNavigate();

  async function pause() {
    await updateSource(source.id, { enabled: !source.enabled });
    setFormKey((k) => k + 1);
    reload();
  }

  return (
    <>
      <div className="mod-layout src-layout">
        <div className="ms-main">
          {provider ? (
            <SourceForm key={`${source.id}:${formKey}`} provider={provider} source={source} groups={groups.data ?? []}
              submitLabel="Speichern"
              rules={<RulesTable sourceId={source.id} groups={groups.data ?? []} />}
              onSubmit={async (input) => {
                const { provider_id: _ignored, ...rest } = input;
                await updateSource(source.id, rest);
                say('Gespeichert.');
                setFormKey((k) => k + 1);
                reload();
              }} />
          ) : (
            <section className="card fx-card">Der Anschluss «{source.provider_id}» ist auf diesem Server nicht installiert.</section>
          )}
          {source.errors > 0 && <ErrorsPanel sourceId={source.id} />}
        </div>
        <aside className="mod-side">
          <section className="card fx-card" aria-labelledby="src-state">
            <div className="ms-card-head">
              <h2 id="src-state" className="fx-title" style={{ flex: 1 }}>Zustand</h2>
              <StateChip source={source} />
            </div>
            <dl className="src-facts">
              <div><dt>Dateien</dt><dd className="mono">{formatNumber(source.files)}</dd></div>
              <div><dt>Im Index</dt><dd className="mono">{formatNumber(source.indexed)}</dd></div>
              <div><dt>Nicht lesbar</dt><dd>{source.errors ? <Link to={`/admin/quellen/${source.id}?zustand=probleme`}>{formatNumber(source.errors)} ansehen</Link> : '–'}</dd></div>
              <div><dt>Zuletzt gelesen</dt><dd>{source.last_sync ? formatAgo(source.last_sync) : 'noch nie'}</dd></div>
              {source.next_run && source.enabled && (
                <div>
                  <dt>Nächster Abgleich</dt>
                  <dd>{formatIn(source.next_run.at)}{source.next_run.every_seconds ? `, alle ${formatInterval(source.next_run.every_seconds)}` : ''}</dd>
                </div>
              )}
            </dl>
          </section>
          <section className="card fx-card" aria-labelledby="src-runs">
            <div className="ms-card-head">
              <h2 id="src-runs" className="fx-title" style={{ flex: 1 }}>Letzte Läufe</h2>
              <Link to="/admin/aufgaben" className="mod-muted">Alle in Aufgaben ›</Link>
            </div>
            {source.runs.length === 0 && <div className="mod-muted">Noch keine.</div>}
            <ul className="src-runs">
              {source.runs.map((r) => (
                <li key={r.id}>
                  <span className={`src-dot tone-${r.ok === null ? 'blue' : r.ok ? 'green' : 'red'}`} aria-hidden="true" />
                  <Link to={`/admin/aufgaben/${r.id}`}>{r.text}</Link>
                  <span className="mod-muted">{formatAgo(r.at)}</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="card fx-card src-more-actions" aria-labelledby="src-more">
            <h2 id="src-more" className="fx-title">Weitere Aktionen</h2>
            <button type="button" className="link-button" onClick={() => setCopying(true)}>Duplizieren, z. B. für eine andere Freigabe</button>
            <Link to={`/admin/quellen/${source.id}`}>Inhalt durchsehen</Link>
            <button type="button" className="link-button" onClick={pause}>{source.enabled ? 'Pausieren' : 'Fortsetzen'}</button>
            <div className="src-remove">
              <button type="button" className="link-button danger" onClick={() => setRemoving(true)}>Quelle entfernen …</button>
              <span className="mod-muted">entfernt sie nur aus Dossra, nie vom NAS</span>
            </div>
          </section>
        </aside>
      </div>
      <DuplicateDialog source={copying ? source : null} provider={provider} onClose={() => setCopying(false)}
        onDone={(copy) => {
          setCopying(false);
          navigate(`/admin/quellen/${copy.id}/einstellungen`);
        }} />
      <RemoveDialog source={removing ? source : null} onClose={() => setRemoving(false)} onRemoved={() => navigate('/admin/quellen')} />
    </>
  );
}

/** "in 12 Min.", "in 3 Std.", "gleich" for a time ahead. */
export function formatIn(iso: string, now: Date = new Date()): string {
  const min = Math.round((new Date(iso).getTime() - now.getTime()) / 60000);
  if (min < 1) return 'gleich';
  if (min < 60) return `in ${min} Min.`;
  const h = Math.round(min / 60);
  return h < 24 ? `in ${h} Std.` : `in ${Math.round(h / 24)} Tagen`;
}

/** Folder rules: a table, and "+ Ordnerregel" opens the form. Rules apply at once, apart from the save bar. */
function RulesTable({ sourceId, groups }: { sourceId: string; groups: string[] }) {
  const rules = useLoad(() => listRules(sourceId), [sourceId]);
  const [editing, setEditing] = useState<Partial<Rule> | null>(null);

  return (
    <div className="src-rules">
      <ErrorBox message={rules.error} />
      {rules.data && rules.data.length > 0 && (
        <div className="src-rule-table" role="table" aria-label="Ordnerregeln">
          <div className="src-rule src-rule-head" role="row">
            <span role="columnheader">Ordner</span><span role="columnheader">NAS-Gruppen</span><span role="columnheader">Notiz</span><span role="columnheader" />
          </div>
          {rules.data.map((r) => (
            <div key={r.id} className="src-rule" role="row">
              <span role="cell" className="mono">{r.path || '(ganze Quelle)'}</span>
              <span role="cell" className="src-chips">
                {r.groups.length ? r.groups.map((g) => <span key={g} className="src-chip">{g}</span>) : <span className="mod-chip tone-amber">niemand</span>}
              </span>
              <span role="cell" className="mod-muted">{r.note}</span>
              <span role="cell" className="src-rule-actions">
                <button type="button" className="link-button" onClick={() => setEditing(r)}>Bearbeiten</button>
                <button type="button" className="link-button danger" onClick={async () => {
                  await deleteRule(r.id);
                  rules.reload();
                }}>Löschen</button>
              </span>
            </div>
          ))}
        </div>
      )}
      {editing ? (
        <RuleForm sourceId={sourceId} groups={groups} rule={editing} onDone={() => {
          setEditing(null);
          rules.reload();
        }} />
      ) : (
        <div><button type="button" className="ghost-button small" onClick={() => setEditing({})}>+ Ordnerregel</button></div>
      )}
    </div>
  );
}

function RuleForm({ sourceId, groups, rule, onDone }: { sourceId: string; groups: string[]; rule: Partial<Rule>; onDone: () => void }) {
  const [path, setPath] = useState(rule.path ?? '');
  const [ruleGroups, setRuleGroups] = useState<string[]>(rule.groups ?? []);
  const [note, setNote] = useState(rule.note ?? '');
  const [folders, setFolders] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Suggest the subfolders of what has been typed so far: "Projekte/" -> "Projekte/2402", "Projekte/2104" …
  const parent = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';
  useEffect(() => {
    let alive = true;
    sourceFolders(sourceId, parent).then((f) => alive && setFolders(f.map((x) => x.path)), () => alive && setFolders([]));
    return () => {
      alive = false;
    };
  }, [sourceId, parent]);

  async function save() {
    setError(null);
    try {
      await putRule({ source_id: sourceId, path_prefix: path, groups: ruleGroups, note: note || null });
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    // Inside the source form: Enter saves the rule, not the source.
    <div className="src-rule-form" onKeyDown={(e) => {
      if (e.key === 'Enter' && !(e.target as HTMLElement).closest('[role="listbox"]')) {
        e.preventDefault();
        void save();
      }
    }}>
      <div className="admin-form-grid">
        <Autocomplete label="Ordner" placeholder="Projekte/2402" value={path} onChange={setPath} data={folders}
          description="Vorschläge nach dem ersten Lesen." />
        <TagsInput label="NAS-Gruppen" data={groups} value={ruleGroups} onChange={setRuleGroups} placeholder="leer = niemand, * = alle" />
        <TextInput label="Notiz" value={note} onChange={(e) => setNote(e.currentTarget.value)} />
      </div>
      {error && <div role="alert" className="admin-check fail">{error}</div>}
      <div className="admin-actions">
        <button type="button" className="primary-button small" onClick={save}>Regel speichern</button>
        <button type="button" className="ghost-button small" onClick={onDone}>Abbrechen</button>
        <span className="mod-muted">Gilt sofort. Die Rechte im Index werden im Hintergrund nachgeführt.</span>
      </div>
    </div>
  );
}

function ErrorsPanel({ sourceId }: { sourceId: string }) {
  const { data } = useLoad(() => sourceErrors(sourceId), [sourceId]);
  if (!data) return null;
  return (
    <section className="card fx-card" id="nicht-lesbar" aria-labelledby="src-errors">
      <h2 id="src-errors" className="fx-title">Nicht lesbare Dateien</h2>
      <div className="src-rule-table">
        {data.map((d) => (
          <div key={d.id} className="src-error-row">
            <span className="mono">{d.path}</span>
            <span className="mod-muted">{d.error}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
