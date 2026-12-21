/**
 * /admin/quellen/:id: one source. Test, read now, edit the connection, folder rules (who sees which folder, mirroring
 * the NAS groups) and the files Dossra could not read.
 */
import { Autocomplete, Modal, TagsInput, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { formatAgo, formatNumber } from '../../format';
import { NotFoundPage } from '../NotFoundPage';
import {
  deleteRule, deleteSource, listGroups, listProviders, listRules, listSources, putRule, sourceErrors, sourceFolders,
  syncSource, testSource, updateSource, type CheckResult,
} from './api';
import { AdminTabs, CheckLine, ErrorBox, Loading, useLoad } from './common';
import { SourceForm } from './SourceForm';

export function SourceDetailPage() {
  const { id = '' } = useParams();
  const sources = useLoad(listSources);
  const providers = useLoad(listProviders);
  const groups = useLoad(listGroups);
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const navigate = useNavigate();

  if (sources.error || providers.error) return (<><AdminTabs /><ErrorBox message={sources.error ?? providers.error} /></>);
  if (!sources.data || !providers.data) return (<><AdminTabs /><Loading /></>);
  const source = sources.data.find((s) => s.id === id);
  if (!source) return <NotFoundPage />;
  const provider = providers.data.find((p) => p.id === source.provider_id);

  async function test() {
    setCheck(null);
    try {
      setCheck(await testSource(source!.id));
    } catch (e) {
      setCheck({ ok: false, detail: (e as Error).message });
    }
    sources.reload();
  }

  async function sync() {
    try {
      const r = await syncSource(source!.id);
      setMessage(r.queued ? 'Lesen gestartet. Den Fortschritt siehst du unter Aufträge.' : 'Läuft schon.');
    } catch (e) {
      setMessage((e as Error).message);
    }
  }

  return (
    <>
      <AdminTabs />
      <div className="schild">
        <div className="schild-head">
          <span className="schild-title">{source.name}</span>
          <span className="tag">{source.provider}</span>
        </div>
        <div className="schild-grid admin-stats">
          <div><div className="label">Dateien</div><div className="value mono">{formatNumber(source.files)}</div></div>
          <div><div className="label">Indexiert</div><div className="value mono">{formatNumber(source.indexed)}</div></div>
          <div><div className="label">Nicht lesbar</div><div className="value mono">{formatNumber(source.errors)}</div></div>
          <div><div className="label">Gelesen</div><div className="value mono">{source.last_sync ? formatAgo(source.last_sync) : 'noch nie'}</div></div>
        </div>
        <div className="schild-body">
          {source.status && <div style={{ color: 'var(--d-muted)' }}>Letzter Status: {source.status}</div>}
          <div className="admin-actions">
            <button type="button" className="open-button" onClick={test}>Verbindung testen</button>
            <button type="button" className="primary-button" onClick={sync}>Jetzt lesen</button>
            <span style={{ flex: 1 }} />
            <button type="button" className="danger-button" onClick={() => setConfirmDelete(true)}>Quelle entfernen</button>
          </div>
          <CheckLine result={check} />
          {message && <div role="status" style={{ fontSize: 13 }}>{message}</div>}
        </div>
      </div>

      <RulesPanel sourceId={source.id} groups={groups.data ?? []} />

      <div className="admin-panel">
        <div className="admin-panel-head"><span className="label">Verbindung</span></div>
        {provider ? (
          <SourceForm key={source.id + (source.last_sync ?? '')} provider={provider} source={source} groups={groups.data ?? []}
            submitLabel="Änderungen speichern"
            onSubmit={async (input) => {
              const { provider_id: _ignored, ...rest } = input;
              await updateSource(source.id, rest);
              setMessage('Gespeichert.');
              sources.reload();
            }} />
        ) : (
          <div className="admin-panel-body">Der Anschluss «{source.provider_id}» ist auf diesem Server nicht installiert.</div>
        )}
      </div>

      {source.errors > 0 && <ErrorsPanel sourceId={source.id} />}

      <Modal className="admin-modal" opened={confirmDelete} onClose={() => setConfirmDelete(false)} title="Quelle entfernen?" centered>
        <p style={{ marginTop: 0 }}>
          «{source.name}» und alle {formatNumber(source.files)} Dateien daraus verschwinden aus der Suche. Auf dem NAS
          ändert sich nichts.
        </p>
        <div className="admin-actions">
          <button type="button" className="danger-button" onClick={async () => {
            await deleteSource(source.id);
            navigate('/admin/quellen');
          }}>Entfernen</button>
          <button type="button" className="open-button" onClick={() => setConfirmDelete(false)}>Abbrechen</button>
        </div>
      </Modal>
    </>
  );
}

function RulesPanel({ sourceId, groups }: { sourceId: string; groups: string[] }) {
  const rules = useLoad(() => listRules(sourceId), [sourceId]);
  const [path, setPath] = useState('');
  const [ruleGroups, setRuleGroups] = useState<string[]>([]);
  const [note, setNote] = useState('');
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

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await putRule({ source_id: sourceId, path_prefix: path, groups: ruleGroups, note: note || null });
      setPath('');
      setRuleGroups([]);
      setNote('');
      rules.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="admin-panel">
      <div className="admin-panel-head">
        <span className="label">Ordnerregeln</span>
        <span style={{ fontSize: 13, color: 'var(--d-muted)' }}>
          Wie auf dem NAS: wer welchen Ordner sieht. Die genaueste Regel gilt. Leer = niemand, * = alle.
        </span>
      </div>
      <ErrorBox message={rules.error} />
      {rules.data && rules.data.length > 0 && (
        <table className="planliste">
          <thead><tr><th>Ordner</th><th>NAS-Gruppen</th><th>Notiz</th><th /></tr></thead>
          <tbody>
            {rules.data.map((r) => (
              <tr key={r.id} className="static">
                <td className="path" style={{ fontSize: 13 }}>{r.path || '(ganze Quelle)'}</td>
                <td>{r.groups.length ? r.groups.map((g) => <span key={g} className="tag" style={{ marginRight: 4 }}>{g}</span>) : <b>niemand</b>}</td>
                <td style={{ fontSize: 13 }}>{r.note}</td>
                <td style={{ textAlign: 'right' }}>
                  <button type="button" className="open-button" onClick={() => {
                    setPath(r.path);
                    setRuleGroups(r.groups);
                    setNote(r.note ?? '');
                  }}>Bearbeiten</button>{' '}
                  <button type="button" className="danger-button" onClick={async () => {
                    await deleteRule(r.id);
                    rules.reload();
                  }}>Löschen</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <form onSubmit={save} className="admin-panel-body">
        <div className="admin-form-grid">
          <Autocomplete label="Ordner" placeholder="Projekte/2402" value={path} onChange={setPath} data={folders}
            description="Pfad in der Quelle. Vorschläge nach dem ersten Lesen." />
          <TagsInput label="NAS-Gruppen" data={groups} value={ruleGroups} onChange={setRuleGroups} placeholder="z. B. projekte" />
          <TextInput label="Notiz" value={note} onChange={(e) => setNote(e.currentTarget.value)} />
        </div>
        {error && <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>{error}</div>}
        <div className="admin-actions">
          <button type="submit" className="primary-button">Regel speichern</button>
          <span style={{ fontSize: 13, color: 'var(--d-muted)' }}>Die Rechte im Index werden danach im Hintergrund nachgeführt.</span>
        </div>
      </form>
    </div>
  );
}

function ErrorsPanel({ sourceId }: { sourceId: string }) {
  const { data } = useLoad(() => sourceErrors(sourceId), [sourceId]);
  if (!data) return null;
  return (
    <div className="admin-panel">
      <div className="admin-panel-head"><span className="label">Nicht lesbare Dateien</span></div>
      <table className="planliste">
        <thead><tr><th>Datei</th><th>Grund</th></tr></thead>
        <tbody>
          {data.map((d) => (
            <tr key={d.id} className="static">
              <td className="path" style={{ fontSize: 12 }}>{d.path}</td>
              <td style={{ fontSize: 13 }}>{d.error}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
