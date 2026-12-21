/** Two small admin dialogs: register a new edition, and import a CSV register. */
import { FileInput, Modal, TextInput } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { ApiError } from '../../api';
import { importCsv, newEdition, normLabel, type Norm } from './api';

function ErrorLine({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>
      {error}
    </div>
  );
}

/**
 * A new edition appears: the server registers it, marks this one "ersetzt" and alerts every active project that
 * works to this edition.
 */
export function NewEditionModal({ norm, opened, onClose, onSaved }: { norm: Norm; opened: boolean; onClose: () => void; onSaved: (n: Norm) => void }) {
  const [edition, setEdition] = useState('');
  const [validFrom, setValidFrom] = useState('');
  const [title, setTitle] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(await newEdition(norm.id, { edition: edition.trim(), valid_from: validFrom || null, title: title.trim() || null }));
      setEdition('');
      setValidFrom('');
      setTitle('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Speichern hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title={`Neue Ausgabe von ${norm.code}`}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div style={{ fontSize: 14, color: 'var(--d-muted)' }}>
          {normLabel(norm)} wird als «ersetzt» markiert. Aktive Projekte, die damit arbeiten, bekommen eine Meldung.
        </div>
        <TextInput label="Neue Ausgabe" placeholder="2024" required value={edition} onChange={(e) => setEdition(e.currentTarget.value)} />
        <TextInput label="Gilt ab" type="date" value={validFrom} onChange={(e) => setValidFrom(e.currentTarget.value)} />
        <TextInput label="Titel" description="Leer lassen, wenn er gleich bleibt" value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
        <ErrorLine error={error} />
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="open-button" onClick={onClose}>
            Abbrechen
          </button>
          <button type="submit" className="primary-button" disabled={busy || edition.trim().length < 2}>
            {busy ? 'Speichern …' : 'Ausgabe erfassen'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Upload a register as CSV. Existing entries (same number and edition) are updated, new ones added. */
export function ImportModal({ opened, onClose, onDone }: { opened: boolean; onClose: () => void; onDone: (count: number) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const { imported } = await importCsv(file);
      setFile(null);
      onDone(imported);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Der Import hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title="Register aus CSV importieren">
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div style={{ fontSize: 14, color: 'var(--d-muted)' }}>
          Spalten: <span className="mono">code, edition, title, publisher, status, viewer_url, topics, keywords</span>. Listen mit
          Strichpunkt trennen. Status «ungeprüft» wird als «gültig, nicht geprüft» übernommen. Gleiche Nummer und Ausgabe
          werden aktualisiert.
        </div>
        <FileInput label="CSV-Datei" placeholder="Datei wählen" accept=".csv,text/csv" value={file} onChange={setFile} clearable />
        <ErrorLine error={error} />
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="open-button" onClick={onClose}>
            Abbrechen
          </button>
          <button type="submit" className="primary-button" disabled={busy || !file}>
            {busy ? 'Importieren …' : 'Importieren'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
