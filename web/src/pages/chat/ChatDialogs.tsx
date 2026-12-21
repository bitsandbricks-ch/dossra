/** The small dialogs of the chat page: rename, change the project, delete a chat or one answer. */
import { Modal, Select, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import type { SearchOptions } from '../../api';
import { useFeatures } from '../../features';
import { failed } from '../search/ai';
import { changeChat, deleteAnswer, deleteChat, type Chat } from './api';

export type Dialog = { kind: 'rename' | 'project' | 'delete'; chat: Chat } | { kind: 'answer'; id: string };

/** Projects to choose from; the first entry stands for none. */
export function ProjectSelect({ projects, value, onChange, label }: {
  projects: SearchOptions['projects'];
  value: string | null;
  onChange: (id: string | null) => void;
  label: string;
}) {
  const { labels } = useFeatures();
  return (
    <Select label={label} searchable clearable placeholder={`Ohne ${labels.project}: sucht überall`} value={value} onChange={onChange}
      nothingFoundMessage="Nichts gefunden" data={projects.map((p) => ({ value: p.id, label: `${p.number} ${p.name}` }))} />
  );
}

export function ChatDialogs({ dialog, projects, onClose, onDone }: {
  dialog: Dialog | null;
  projects: SearchOptions['projects'];
  onClose: () => void;
  /** Saved or deleted. */
  onDone: (dialog: Dialog) => void;
}) {
  const { labels } = useFeatures();
  const [title, setTitle] = useState('');
  const [project, setProject] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setError(null);
    if (dialog && dialog.kind !== 'answer') {
      setTitle(dialog.chat.title);
      setProject(dialog.chat.project?.id ?? null);
    }
  }, [dialog]);
  if (!dialog) return null;

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDone(dialog);
    } catch (e) {
      setError(failed(e));
    } finally {
      setBusy(false);
    }
  };
  const form = (heading: string, button: string, action: () => Promise<unknown>, body: ReactNode, danger = false, ready = true) => (
    <Modal opened onClose={onClose} title={heading} radius="lg" centered>
      <form className="chat-dialog" onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (ready && !busy) void run(action);
      }}>
        {body}
        {error && <div className="notice error" role="alert">{error}</div>}
        <div className="chat-dialog-foot">
          <button type="button" className="quiet-button" onClick={onClose}>Abbrechen</button>
          <button type="submit" className={danger ? 'primary-button chat-delete' : 'primary-button'} disabled={busy || !ready}>{button}</button>
        </div>
      </form>
    </Modal>
  );
  switch (dialog.kind) {
    case 'rename':
      return form('Chat umbenennen', 'Speichern', () => changeChat(dialog.chat.id, { title: title.trim() }),
        <TextInput label="Name" maxLength={200} value={title} onChange={(e) => setTitle(e.currentTarget.value)} data-autofocus />, false, title.trim() !== '');
    case 'project':
      return form(`${labels.project} ändern`, 'Speichern', () => changeChat(dialog.chat.id, { projekt: project }), <>
        <ProjectSelect label={labels.project} projects={projects} value={project} onChange={setProject} />
        <p>Neue Fragen suchen dort. Die bisherigen Antworten bleiben, wie sie sind.</p>
      </>);
    case 'delete':
      return form('Chat löschen?', 'Löschen', () => deleteChat(dialog.chat.id),
        <p>«{dialog.chat.title}» verschwindet endgültig, mit allen Antworten. Auch andere im Büro finden sie nicht mehr. Die Dateien bleiben.</p>, true);
    case 'answer':
      return form('Antwort löschen?', 'Löschen', () => deleteAnswer(dialog.id),
        <p>Die Frage und ihre Antwort verschwinden endgültig aus dem Chat und aus der Suche, auch für alle anderen im Büro. Die Dateien bleiben.</p>, true);
  }
}
