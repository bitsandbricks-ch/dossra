/**
 * /meldungen/seiten: laws and public pages Dossra checks weekly for changes (Fedlex, EUR-Lex, the VKF feed, cantonal
 * building law). A new version or a changed page raises an alert. Free Grundlagen entries are added automatically
 * ("automatisch"); those can be paused, not deleted. Everyone can see the list; admins add, pause, link and delete.
 */
import { useConfirm } from '@bitsandbricks/ui';
import { Modal, Select, Switch, TextInput } from '@mantine/core';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { formatAgo, formatDate } from '../../format';
import { listNorms, normLabel } from '../norms/api';
import { PageHead } from '../norms/NormStatus';
import { addWatch, checkWatchesNow, deleteWatch, listWatches, updateWatch, versionText, WATCH_SOURCES, type Watch } from './api';
import { AlertsTabs } from './AlertsTabs';

export function WatchesPage() {
  const admin = isAdmin(useMe());
  const confirm = useConfirm();
  const [watches, setWatches] = useState<Watch[] | null>(null);
  /** Norm choices for the form ("SIA 358:2010 Geländer …") and short labels for the table ("SIA 358:2010"). */
  const [norms, setNorms] = useState<{ value: string; label: string }[]>([]);
  const [normLabels, setNormLabels] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);

  const load = useCallback(() => {
    listWatches().then(
      (w) => {
        setWatches(w);
        setError(null);
      },
      (e: Error) => setError(e.message),
    );
  }, []);

  useEffect(load, [load]);
  useEffect(() => {
    listNorms().then((all) => {
      setNorms(all.map((n) => ({ value: n.id, label: `${normLabel(n)} ${n.title}` })));
      setNormLabels(Object.fromEntries(all.map((n) => [n.id, normLabel(n)])));
    }, () => {});
  }, []);

  async function act(fn: () => Promise<unknown>) {
    try {
      await fn();
      load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function remove(w: Watch) {
    if (await confirm({ title: `«${w.name}» nicht mehr beobachten?`, confirmLabel: 'Löschen' })) {
      await act(() => deleteWatch(w.id));
    }
  }

  async function checkNow() {
    try {
      await checkWatchesNow();
      setMessage('Prüfung gestartet. Geänderte Seiten erscheinen in ein paar Minuten unter Meldungen.');
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="reg">
      <PageHead label="Meldungen" title="Beobachtete Seiten">
        {admin && (
          <>
            <button type="button" className="soft-button" onClick={() => void checkNow()}>
              Jetzt prüfen
            </button>
            <button type="button" className="primary-button" onClick={() => setAddOpen(true)}>
              Seite hinzufügen
            </button>
          </>
        )}
      </PageHead>
      <AlertsTabs />
      <div style={{ fontSize: 14, color: 'var(--d-muted)' }}>
        Dossra prüft diese Gesetze und öffentlichen Seiten einmal pro Woche und meldet eine neue Fassung oder einen geänderten
        Inhalt. Grundlagen mit freiem Volltext (Fedlex, EUR-Lex, VKF) kommen automatisch dazu. Ob die Änderung für ein Projekt
        wichtig ist, prüft ihr selbst.
      </div>

      {message && (
        <div className="notice" role="status">
          {message}
        </div>
      )}
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {watches && watches.length === 0 && (
        <div className="notice">
          <span className="label">Keine Seiten</span>
          <div>Es wird noch keine Seite beobachtet.</div>
        </div>
      )}
      {watches && watches.length > 0 && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr>
                <th>Seite</th>
                <th>Norm</th>
                <th>Geprüft</th>
                <th>Geändert</th>
                <th>Aktiv</th>
                {admin && <th />}
              </tr>
            </thead>
            <tbody>
              {watches.map((w) => (
                <tr key={w.id} style={{ cursor: 'default' }}>
                  <td>
                    <div className="doc-name">{w.name}</div>
                    <div className="path">
                      <a href={w.url} target="_blank" rel="noreferrer noopener">
                        {w.url}
                      </a>
                    </div>
                    <div className="path" style={{ marginTop: 2 }}>
                      {[WATCH_SOURCES[w.source] ?? w.source, w.auto ? 'automatisch' : null, versionText(w)].filter(Boolean).join(' · ')}
                    </div>
                    {w.status?.startsWith('Fehler') && <div className="warn-note" style={{ marginTop: 6, fontSize: 12, padding: '4px 8px' }}>{w.status}</div>}
                  </td>
                  <td className="cell-mono">{w.norm_id && <Link to={`/normen/${w.norm_id}`}>{normLabels[w.norm_id] ?? 'Norm'}</Link>}</td>
                  <td className="cell-mono" title={formatDate(w.last_checked)}>
                    {formatAgo(w.last_checked) || 'noch nie'}
                  </td>
                  <td className="cell-mono">{formatDate(w.last_changed) || '–'}</td>
                  <td>
                    <Switch aria-label={`${w.name} beobachten`} checked={w.enabled} disabled={!admin}
                      onChange={(e) => {
                        const enabled = e.currentTarget.checked;
                        void act(() => updateWatch(w.id, { enabled }));
                      }} />
                  </td>
                  {admin && (
                    <td style={{ textAlign: 'right' }}>
                      {w.auto ? (
                        <span className="path" title="Automatisch aus den Grundlagen. Zum Abschalten pausieren.">aus Grundlagen</span>
                      ) : (
                        <button type="button" className="soft-button danger" onClick={() => void remove(w)}>
                          Löschen
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <AddWatchModal opened={addOpen} norms={norms} onClose={() => setAddOpen(false)}
        onSaved={() => {
          setAddOpen(false);
          load();
        }} />
    </div>
  );
}

function AddWatchModal({ opened, norms, onClose, onSaved }: { opened: boolean; norms: { value: string; label: string }[]; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [normId, setNormId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await addWatch({ name: name.trim(), url: url.trim(), norm_id: normId });
      setName('');
      setUrl('');
      setNormId(null);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Speichern hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title="Seite beobachten">
      <form onSubmit={submit} className="reg" style={{ gap: 12 }}>
        <TextInput label="Name" placeholder="VKF Brandschutzvorschriften" required value={name} onChange={(e) => setName(e.currentTarget.value)} />
        <TextInput label="Adresse" placeholder="https://…" type="url" required value={url} onChange={(e) => setUrl(e.currentTarget.value)} />
        <Select label="Zu Norm" description="Optional: die Meldung verweist dann auf diesen Eintrag" data={norms} value={normId}
          onChange={setNormId} clearable searchable />
        {error && (
          <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>
            {error}
          </div>
        )}
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="soft-button" onClick={onClose}>
            Abbrechen
          </button>
          <button type="submit" className="primary-button" disabled={busy || !name.trim() || !url.trim()}>
            {busy ? 'Speichern …' : 'Hinzufügen'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
