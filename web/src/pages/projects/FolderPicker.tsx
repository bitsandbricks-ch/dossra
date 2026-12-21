/**
 * Pick a NAS folder to link to a project. Step 1: the source (NAS share). Step 2: walk down the
 * folders. The server lists only folders with files the signed-in person may see, so the picker
 * never shows a folder name the NAS hides.
 */
import { Modal } from '@mantine/core';
import { useEffect, useState } from 'react';
import { ApiError } from '../../api';
import { formatNumber } from '../../format';
import { folderOptions, linkFolder, type FolderOptions } from './api';

interface Props {
  projectId: string;
  opened: boolean;
  onClose: () => void;
  onLinked: () => void;
}

export function FolderPicker({ projectId, opened, onClose, onLinked }: Props) {
  const [source, setSource] = useState<{ id: string; name: string } | null>(null);
  const [path, setPath] = useState('');
  const [data, setData] = useState<FolderOptions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!opened) return;
    let alive = true;
    setError(null);
    folderOptions(projectId, source?.id, path).then(
      (d) => alive && setData(d),
      (e) => alive && setError(e instanceof ApiError ? e.message : 'Ordner konnten nicht geladen werden.'),
    );
    return () => {
      alive = false;
    };
  }, [opened, projectId, source, path]);

  function close() {
    setSource(null);
    setPath('');
    setData(null);
    onClose();
  }

  async function link() {
    if (!source || !path) return;
    setBusy(true);
    setError(null);
    try {
      await linkFolder(projectId, source.id, path);
      onLinked();
      close();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Verknüpfen ging nicht.');
    } finally {
      setBusy(false);
    }
  }

  const crumbs = path ? path.split('/') : [];

  return (
    <Modal opened={opened} onClose={close} title="Ordner verknüpfen" size="lg">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="path" style={{ fontSize: 12 }} aria-label="Aktueller Ordner">
          <button type="button" className="chip-add" onClick={() => (setSource(null), setPath(''))}>
            Quellen
          </button>
          {source && (
            <>
              {' / '}
              <button type="button" className="chip-add" onClick={() => setPath('')}>
                {source.name}
              </button>
            </>
          )}
          {crumbs.map((c, i) => (
            <span key={i}>
              {' / '}
              <button type="button" className="chip-add" onClick={() => setPath(crumbs.slice(0, i + 1).join('/'))}>
                {c}
              </button>
            </span>
          ))}
        </div>

        {error && (
          <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>
            {error}
          </div>
        )}

        {data && !source && (
          <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {data.sources.length === 0 && <li>Du siehst in keiner Quelle Dateien.</li>}
            {data.sources.map((s) => (
              <li key={s.id} style={{ borderBottom: '1px solid var(--d-line)' }}>
                <button type="button" className="chip-add" style={{ border: 0, width: '100%', textAlign: 'left', padding: '10px 4px' }}
                  onClick={() => setSource(s)}>
                  {s.name}
                </button>
              </li>
            ))}
          </ul>
        )}

        {data && source && (
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, maxHeight: '50vh', overflow: 'auto' }}>
            {data.folders.length === 0 && <li style={{ color: 'var(--d-muted)', fontSize: 14 }}>Keine Unterordner.</li>}
            {data.folders.map((f) => (
              <li key={f.path} style={{ borderBottom: '1px solid var(--d-line)', display: 'flex', alignItems: 'center' }}>
                <button type="button" className="chip-add" style={{ border: 0, flex: 1, textAlign: 'left', padding: '10px 4px' }}
                  onClick={() => setPath(f.path)}>
                  {f.name}
                </button>
                <span className="cell-mono" style={{ color: 'var(--d-faint)' }}>
                  {formatNumber(f.files)} {f.files === 1 ? 'Datei' : 'Dateien'}
                </span>
              </li>
            ))}
          </ul>
        )}

        <div style={{ display: 'flex', gap: 12, alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ fontSize: 13, color: 'var(--d-muted)' }}>
            {source && path && data ? `${formatNumber(data.files)} ${data.files === 1 ? 'Datei' : 'Dateien'}, die du siehst` : 'Wähle einen Ordner.'}
          </span>
          <button type="button" className="primary-button" disabled={!source || !path || busy} onClick={link}>
            {busy ? 'Verknüpfen …' : 'Diesen Ordner verknüpfen'}
          </button>
        </div>
      </div>
    </Modal>
  );
}
