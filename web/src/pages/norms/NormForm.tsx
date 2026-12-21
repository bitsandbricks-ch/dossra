/**
 * Create or edit a register entry (admins). Sections hold only the section number, a short title and the office's
 * own words: never copy norm text in here. Full text comes only through "Volltext im Index" (docs/grundlagen.md).
 */
import { Checkbox, Modal, Select, Textarea, TextInput } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { ApiError } from '../../api';
import { createNorm, NORM_STATUSES, PACKS, splitList, updateNorm, type Norm, type NormInput, type NormSection } from './api';

interface Props {
  /** The entry to edit, or null to register a new one. */
  norm: Norm | null;
  opened: boolean;
  onClose: () => void;
  onSaved: (n: Norm) => void;
}

export function NormForm({ norm, opened, onClose, onSaved }: Props) {
  return (
    <Modal opened={opened} onClose={onClose} title={norm ? 'Eintrag bearbeiten' : 'Norm erfassen'} size="lg">
      {/* key: a fresh form each time it opens */}
      {opened && <NormFormBody key={norm?.id ?? 'new'} norm={norm} onClose={onClose} onSaved={onSaved} />}
    </Modal>
  );
}

function NormFormBody({ norm, onClose, onSaved }: Omit<Props, 'opened'>) {
  const [code, setCode] = useState(norm?.code ?? '');
  const [edition, setEdition] = useState(norm?.edition ?? '');
  const [title, setTitle] = useState(norm?.title ?? '');
  const [publisher, setPublisher] = useState(norm?.publisher ?? 'SIA');
  const [status, setStatus] = useState(norm?.status ?? 'gültig');
  const [validFrom, setValidFrom] = useState(norm?.valid_from ?? '');
  const [topics, setTopics] = useState((norm?.topics ?? []).join('; '));
  const [keywords, setKeywords] = useState((norm?.keywords ?? []).join('; '));
  const [viewerUrl, setViewerUrl] = useState(norm?.viewer_url ?? '');
  const [note, setNote] = useState(norm?.office_note ?? '');
  const [verified, setVerified] = useState(norm?.verified ?? false);
  const [pack, setPack] = useState<string | null>(norm?.pack ?? null);
  const [fullTextUrl, setFullTextUrl] = useState(norm?.full_text_url ?? '');
  const [filePath, setFilePath] = useState(norm?.file_path ?? '');
  const [deadline, setDeadline] = useState(norm?.deadline ?? '');
  const [textIndexed, setTextIndexed] = useState(norm?.text_indexed ?? false);
  const [licenceNote, setLicenceNote] = useState(norm?.licence_note ?? '');
  const [sections, setSections] = useState<NormSection[]>(norm?.sections ?? []);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const setSection = (i: number, key: keyof NormSection, value: string) =>
    setSections((rows) => rows.map((r, j) => (j === i ? { ...r, [key]: value } : r)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: NormInput = {
      title: title.trim(),
      status,
      valid_from: validFrom || null,
      topics: splitList(topics),
      keywords: splitList(keywords),
      sections: sections.filter((s) => s.ziffer.trim()).map((s) => ({ ziffer: s.ziffer.trim(), titel: s.titel ?? '', notiz: s.notiz ?? '' })),
      viewer_url: viewerUrl.trim() || null,
      office_note: note.trim() || null,
      verified,
      pack,
      full_text_url: fullTextUrl.trim() || null,
      file_path: filePath.trim() || null,
      deadline: deadline || null,
      text_indexed: textIndexed,
      licence_note: licenceNote.trim() || null,
    };
    try {
      const saved = norm
        ? await updateNorm(norm.id, body)
        : await createNorm({ ...body, code: code.trim(), edition: edition.trim(), publisher: publisher.trim() || 'SIA' });
      onSaved(saved);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Speichern hat nicht geklappt.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="reg" style={{ gap: 12 }}>
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr', gap: 12 }}>
        <TextInput label="Nummer" placeholder="SIA 358" required value={code} disabled={!!norm}
          onChange={(e) => setCode(e.currentTarget.value)} />
        <TextInput label="Ausgabe" placeholder="2010" required value={edition} disabled={!!norm}
          onChange={(e) => setEdition(e.currentTarget.value)} />
        <TextInput label="Herausgeber" value={publisher} disabled={!!norm} onChange={(e) => setPublisher(e.currentTarget.value)} />
      </div>
      <TextInput label="Titel" required value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <Select label="Status" data={[...NORM_STATUSES]} value={status} allowDeselect={false}
          onChange={(v) => setStatus(v ?? 'gültig')} />
        <TextInput label="Gilt ab" type="date" value={validFrom} onChange={(e) => setValidFrom(e.currentTarget.value)} />
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <Select label="Paket" placeholder="Aus der Nummer" data={PACKS.map((p) => ({ value: p.key, label: p.label }))} value={pack}
          clearable onChange={setPack} />
        <TextInput label="Frist" description="Verträge: letzter Tag für Kündigung oder Rüge" type="date" value={deadline}
          onChange={(e) => setDeadline(e.currentTarget.value)} />
      </div>
      <TextInput label="Themen" description="Mit Strichpunkt trennen" placeholder="Absturzsicherung; Geländer" value={topics}
        onChange={(e) => setTopics(e.currentTarget.value)} />
      <TextInput label="Stichwörter" description="Mit Strichpunkt trennen" value={keywords}
        onChange={(e) => setKeywords(e.currentTarget.value)} />
      <TextInput label="Link zum Viewer" placeholder="https://…" type="url" value={viewerUrl}
        onChange={(e) => setViewerUrl(e.currentTarget.value)} />
      <TextInput label="Link zum Volltext" description="Frei zugängliche Texte (Fedlex, EUR-Lex, VKF). Bleibt auch ohne Volltext im Index gespeichert."
        placeholder="https://www.fedlex.admin.ch/…" type="url" value={fullTextUrl} onChange={(e) => setFullTextUrl(e.currentTarget.value)} />
      <TextInput label="Datei im Büroarchiv" description="Eigene Vorgaben, Verträge und eigene Kopien bezahlter Normen: Pfad wie in der Suche"
        placeholder="_Office/Vorlagen/…" value={filePath} onChange={(e) => setFilePath(e.currentTarget.value)} />
      <Checkbox label="Volltext im Index: Text laden und mit Seitenzahl durchsuchbar machen" checked={textIndexed}
        description="Aus der Datei im Büroarchiv, sonst vom Link. Ausschalten löscht den Text, Link und Datei bleiben."
        onChange={(e) => setTextIndexed(e.currentTarget.checked)} />
      {textIndexed && (
        <Textarea label="Lizenz und Quelle" autosize minRows={2} placeholder="Leer lassen: Dossra schreibt Quelle und Bedingungen selbst"
          value={licenceNote} onChange={(e) => setLicenceNote(e.currentTarget.value)} />
      )}
      <Textarea label="Notiz des Büros" autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />

      <div>
        <span className="label">Ziffern</span>
        <div className="warn-note" style={{ fontSize: 12, margin: '4px 0 8px' }}>
          Nur Ziffer, Stichwort und eigene Worte. <b>Keinen Normtext abschreiben</b> (SIA-Lizenz).
        </div>
        {sections.map((s, i) => (
          <div key={i} style={{ display: 'grid', gridTemplateColumns: '80px 1fr 2fr auto', gap: 8, marginBottom: 6 }}>
            <TextInput aria-label={`Ziffer ${i + 1}`} placeholder="3.1" value={s.ziffer} onChange={(e) => setSection(i, 'ziffer', e.currentTarget.value)} />
            <TextInput aria-label={`Stichwort ${i + 1}`} placeholder="Stichwort" value={s.titel ?? ''}
              onChange={(e) => setSection(i, 'titel', e.currentTarget.value)} />
            <TextInput aria-label={`Eigene Notiz ${i + 1}`} placeholder="Eigene Notiz" value={s.notiz ?? ''}
              onChange={(e) => setSection(i, 'notiz', e.currentTarget.value)} />
            <button type="button" className="soft-button" style={{ height: 36 }} aria-label={`Ziffer ${i + 1} entfernen`}
              onClick={() => setSections((rows) => rows.filter((_, j) => j !== i))}>
              ×
            </button>
          </div>
        ))}
        <button type="button" className="soft-button" style={{ height: 32 }} onClick={() => setSections((rows) => [...rows, { ziffer: '', titel: '', notiz: '' }])}>
          + Ziffer
        </button>
      </div>

      <Checkbox label="Geprüft: Nummer, Ausgabe und Status stimmen mit dem Katalog des Herausgebers überein" checked={verified}
        onChange={(e) => setVerified(e.currentTarget.checked)} />
      {error && (
        <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>
          {error}
        </div>
      )}
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <button type="button" className="soft-button" onClick={onClose}>
          Abbrechen
        </button>
        <button type="submit" className="primary-button" disabled={busy || !title.trim() || (!norm && (!code.trim() || !edition.trim()))}>
          {busy ? 'Speichern …' : 'Speichern'}
        </button>
      </div>
    </form>
  );
}
