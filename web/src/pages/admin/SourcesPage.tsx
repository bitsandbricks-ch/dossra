/**
 * /admin/quellen: every file source in one row with its address, files, last read and state in plain German, and a
 * ⋯ menu per source (board "Idee 24"). "Duplizieren" copies a source with another share. /admin/quellen/neu adds one.
 */
import { Menu, Modal } from '@mantine/core';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { formatAgo, formatNumber } from '../../format';
import {
  createSource, deleteSource, listGroups, listProviders, listSources, syncSource, testSource, updateSource,
  type Provider, type Source,
} from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';
import { DuplicateDialog } from './DuplicateDialog';
import { SourceForm } from './SourceForm';

export const STATE_TONE: Record<Source['state_state'], string> = { ok: 'green', error: 'red', paused: 'grey', never: 'blue' };

export function StateChip({ source }: { source: Source }) {
  return (
    <span className="src-state">
      <span className={`src-dot tone-${STATE_TONE[source.state_state]}`} aria-hidden="true" />
      <span className={`mod-chip tone-${STATE_TONE[source.state_state]}`}>{source.state_text}</span>
    </span>
  );
}

export function SourcesPage() {
  const { data, error, reload } = useLoad(listSources);
  const providers = useLoad(listProviders);
  const [copyOf, setCopyOf] = useState<Source | null>(null);
  const [removing, setRemoving] = useState<Source | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const navigate = useNavigate();

  /** Runs an action and shows what it returns (or its error) above the list. */
  async function act(run: () => Promise<string>) {
    setMessage(null);
    try {
      setMessage(await run());
    } catch (e) {
      setMessage((e as Error).message);
    }
    reload();
  }

  const syncAll = () => act(async () => {
    for (const s of (data ?? []).filter((x) => x.enabled)) await syncSource(s.id);
    return 'Alle Quellen werden gelesen. Den Fortschritt siehst du unter Aufgaben.';
  });
  const total = (data ?? []).reduce((n, s) => n + s.files, 0);

  return (
    <>
      <AdminTabs />
      <ErrorBox message={error} />
      <div className="admin-actions">
        <div className="admin-intro" style={{ flex: 1 }}>
          {data && data.length > 0 && <>{data.length} {data.length === 1 ? 'Quelle' : 'Quellen'} · {formatNumber(total)} Dateien · </>}
          Dossra liest jede Quelle mit einem schreibgeschützten Konto.
        </div>
        {data && data.length > 1 && <button type="button" className="open-button" onClick={syncAll}>Alle jetzt lesen</button>}
        <Link to="/admin/quellen/neu" className="primary-button">+ Quelle hinzufügen</Link>
      </div>
      {message && <div role="status" className="src-message">{message}</div>}
      {!data && !error && <Loading />}
      {data && data.length === 0 && (
        <div className="notice">
          <span className="label">Noch keine Quelle</span>
          <div>Füge die NAS-Freigabe hinzu, damit Dossra die Dateien lesen kann.</div>
        </div>
      )}
      {data && data.length > 0 && (
        <div className="card src-list" role="table" aria-label="Datenquellen">
          <div className="src-row src-head" role="row">
            <span role="columnheader">Name</span>
            <span role="columnheader">Adresse</span>
            <span role="columnheader">Dateien</span>
            <span role="columnheader">Zuletzt gelesen</span>
            <span role="columnheader">Zustand</span>
            <span role="columnheader"><span className="visually-hidden">Aktionen</span></span>
          </div>
          {data.map((s) => (
            <div key={s.id} className="src-row" role="row">
              <span role="cell" className="src-name">
                <Link to={`/admin/quellen/${s.id}`}>{s.name}</Link>
                <small>{s.provider} · sieht {s.default_groups.length ? s.default_groups.join(', ') : 'niemand'}</small>
              </span>
              <span role="cell" className="src-address" title={s.address}>{s.address || '–'}</span>
              <span role="cell" className="src-files">
                <span className="mono">{s.files ? formatNumber(s.files) : '–'}</span>
                {s.errors > 0 && <small>{formatNumber(s.errors)} nicht lesbar</small>}
              </span>
              <span role="cell" className="src-when">{s.last_sync ? formatAgo(s.last_sync) : 'noch nie'}</span>
              <span role="cell"><StateChip source={s} /></span>
              <span role="cell" className="src-actions">
                <Link to={`/admin/quellen/${s.id}/einstellungen`} className="ghost-button small">Bearbeiten</Link>
                <Menu position="bottom-end" radius="md" shadow="md" withinPortal>
                  <Menu.Target>
                    <button type="button" className="src-more" aria-label={`Weitere Aktionen für ${s.name}`}>⋯</button>
                  </Menu.Target>
                  <Menu.Dropdown miw={210}>
                    <Menu.Item onClick={() => navigate(`/admin/quellen/${s.id}/einstellungen`)}>Bearbeiten</Menu.Item>
                    <Menu.Item onClick={() => setCopyOf(s)}>Duplizieren</Menu.Item>
                    <Menu.Item onClick={() => act(async () => {
                      await syncSource(s.id);
                      return `${s.name} wird gelesen. Den Fortschritt siehst du unter Aufgaben.`;
                    })}>Jetzt lesen</Menu.Item>
                    <Menu.Item onClick={() => act(async () => {
                      const r = await testSource(s.id);
                      return `${s.name}: ${r.ok ? 'Verbindung ok.' : `Verbindung fehlgeschlagen. ${r.detail ?? ''}`}`;
                    })}>Verbindung testen</Menu.Item>
                    <Menu.Item onClick={() => navigate(`/dateien/ordner/${s.id}`)}>Dateien durchsehen</Menu.Item>
                    <Menu.Divider />
                    <Menu.Item onClick={() => act(async () => {
                      await updateSource(s.id, { enabled: !s.enabled });
                      return s.enabled ? `${s.name} ist pausiert.` : `${s.name} läuft wieder.`;
                    })}>{s.enabled ? 'Pausieren' : 'Fortsetzen'}</Menu.Item>
                    <Menu.Item color="red" onClick={() => setRemoving(s)}>Entfernen …</Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              </span>
            </div>
          ))}
        </div>
      )}
      <DuplicateDialog source={copyOf} provider={providers.data?.find((p) => p.id === copyOf?.provider_id)}
        onClose={() => setCopyOf(null)}
        onDone={(copy) => {
          setCopyOf(null);
          navigate(`/admin/quellen/${copy.id}/einstellungen`);
        }} />
      <RemoveDialog source={removing} onClose={() => setRemoving(null)} onRemoved={() => {
        setRemoving(null);
        reload();
      }} />
    </>
  );
}

export function RemoveDialog({ source, onClose, onRemoved }: { source: Source | null; onClose: () => void; onRemoved: () => void }) {
  return (
    <Modal radius="lg" opened={source !== null} onClose={onClose} title="Quelle entfernen?" centered>
      <p style={{ marginTop: 0 }}>
        «{source?.name}» und alle {formatNumber(source?.files ?? 0)} Dateien daraus verschwinden aus der Suche. Auf dem
        NAS ändert sich nichts.
      </p>
      <div className="admin-actions">
        <button type="button" className="danger-button" onClick={async () => {
          if (source) await deleteSource(source.id);
          onRemoved();
        }}>Entfernen</button>
        <button type="button" className="open-button" onClick={onClose}>Abbrechen</button>
      </div>
    </Modal>
  );
}

export function NewSourcePage() {
  const providers = useLoad(listProviders);
  const groups = useLoad(listGroups);
  const [picked, setPicked] = useState<Provider | null>(null);
  const navigate = useNavigate();

  return (
    <>
      <AdminTabs />
      <Link to="/admin/quellen" className="ms-back">‹ Datenquellen</Link>
      <ErrorBox message={providers.error} />
      <section className="card fx-card">
        <h2 className="fx-title">Anschluss wählen</h2>
        <div className="src-providers">
          {!providers.data && !providers.error && <Loading />}
          {providers.data?.map((p) => (
            <button key={p.id} type="button" className={`admin-provider${picked?.id === p.id ? ' selected' : ''}`}
              onClick={() => setPicked(p)} aria-pressed={picked?.id === p.id}>
              <div style={{ fontWeight: 600 }}>{p.name}</div>
              <div style={{ fontSize: 13, color: 'var(--d-muted)' }}>{p.description}</div>
            </button>
          ))}
        </div>
      </section>
      {picked && (
        <SourceForm key={picked.id} provider={picked} groups={groups.data ?? []} submitLabel="Quelle speichern"
          onSubmit={async (input) => {
            const s = await createSource(input);
            navigate(`/admin/quellen/${s.id}`);
          }} />
      )}
    </>
  );
}
