/** Create a tag, or rename and move one. */
import { Modal, Select, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '../../api';
import { changeTag, createTag, type Tag } from './api';

/** `tag`: the one to change; without it a new one is created below `parent_id`. */
export interface TagDraft {
  tag?: Tag;
  parent_id: string | null;
}

export function TagDialog({ draft, tags, onClose, onSaved }: {
  /** null: closed. */
  draft: TagDraft | null;
  tags: Tag[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState('');
  const [parent, setParent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const tag = draft?.tag;

  useEffect(() => {
    if (!draft) return;
    setName(draft.tag?.name ?? '');
    setParent(draft.parent_id);
    setError(null);
  }, [draft]);

  // A tag can't go below itself: leave out its own branch.
  const parents = tags.filter((t) => !tag || (t.id !== tag.id && !t.path.startsWith(`${tag.path} › `)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const above = tags.find((t) => t.id === parent);
      if (tag) await changeTag(tag.id, { name, parent_id: parent });
      else await createTag(above ? `${above.path} > ${name}` : name);
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Der Server ist nicht erreichbar. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
    }
  }

  return (
    // Not while saving: the answer would close the next dialog.
    <Modal opened={draft !== null} onClose={() => { if (!busy) onClose(); }} title={tag ? 'Tag ändern' : 'Neuer Tag'}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }} noValidate>
        <TextInput label="Name" required value={name} onChange={(e) => setName(e.currentTarget.value)} data-autofocus />
        <Select label="Liegt unter" placeholder="Zuoberst" data={parents.map((t) => ({ value: t.id, label: t.path }))} value={parent}
          onChange={setParent} searchable clearable />
        {error && <div role="alert" className="file-tags-error">{error}</div>}
        <button type="submit" className="primary-button" disabled={busy || !name.trim()}>{busy ? 'Speichern …' : 'Speichern'}</button>
      </form>
    </Modal>
  );
}
