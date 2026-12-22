/**
 * The "Suche speichern" dialog: name it and choose who sees it. Also used to edit a saved search.
 *
 * The search page opens it with the current query and filters:
 *   <SaveSearchDialog opened={open} onClose={() => setOpen(false)} search={{ query, types, project_id }} />
 */
import { Modal, Select, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '../../api';
import { createSaved, saveOptions, updateSaved, type SaveOptions, type SavedSearch, type Scope } from './api';
import { SCOPE_LABELS } from './scope';

export interface SaveSearchDialogProps {
  opened: boolean;
  onClose: () => void;
  /** The search to save (new) ... */
  search?: { query: string; types: string[]; project_id: string | null };
  /** ... or the saved search to change. */
  existing?: SavedSearch;
  /** Something about this search that saving leaves out. */
  note?: string;
  onSaved?: (saved: SavedSearch) => void;
}

export function SaveSearchDialog({ opened, onClose, search, existing, note, onSaved }: SaveSearchDialogProps) {
  const [options, setOptions] = useState<SaveOptions | null>(null);
  const [name, setName] = useState('');
  const [query, setQuery] = useState('');
  const [scope, setScope] = useState<Scope>('privat');
  const [group, setGroup] = useState<string | null>(null);
  const [project, setProject] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!opened) return;
    setError(null);
    setName(existing?.name ?? search?.query ?? '');
    setQuery(existing?.query ?? search?.query ?? '');
    setScope(existing?.scope ?? 'privat');
    setGroup(existing?.group_name ?? null);
    setProject(existing?.project?.id ?? search?.project_id ?? null);
    saveOptions().then(setOptions, () => setOptions({ buero: false, groups: [], projects: [] }));
  }, [opened, existing, search]);

  const scopes: { value: Scope; label: string }[] = [{ value: 'privat', label: SCOPE_LABELS.privat }];
  if (options?.groups.length) scopes.push({ value: 'gruppe', label: SCOPE_LABELS.gruppe });
  if (options?.projects.length || scope === 'projekt') scopes.push({ value: 'projekt', label: SCOPE_LABELS.projekt });
  if (options?.buero || scope === 'buero') scopes.push({ value: 'buero', label: SCOPE_LABELS.buero });

  // The project of a project search; keep the current one in the list even if it is no longer active.
  const projects = options?.projects ?? [];
  const projectItems = projects.map((p) => ({ value: p.id, label: `${p.number} ${p.name}` }));
  if (existing?.project && !projects.some((p) => p.id === existing.project!.id)) {
    projectItems.push({ value: existing.project.id, label: `${existing.project.number} ${existing.project.name}` });
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body = {
      name: name.trim(),
      query: query.trim(),
      scope,
      group_name: scope === 'gruppe' ? group : null,
      project_id: project,
    };
    try {
      const saved = existing
        ? await updateSaved(existing.id, body)
        : await createSaved({ ...body, types: search?.types ?? [] });
      onSaved?.(saved);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Der Server ist nicht erreichbar. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
    }
  }

  const missing = !name.trim() || (scope === 'gruppe' && !group) || (scope === 'projekt' && !project);

  return (
    <Modal opened={opened} onClose={onClose} title={existing ? 'Gespeicherte Suche ändern' : 'Suche speichern'} radius={0}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }} noValidate>
        <TextInput label="Name" required value={name} onChange={(e) => setName(e.currentTarget.value)} data-autofocus />
        <TextInput label="Suchbegriffe" value={query} onChange={(e) => setQuery(e.currentTarget.value)}
          classNames={{ input: 'mono' }} />
        <Select label="Wer sieht sie?" data={scopes} value={scope} allowDeselect={false}
          onChange={(v) => setScope((v as Scope) ?? 'privat')} />
        {scope === 'gruppe' && (
          <Select label="Team (NAS-Gruppe)" placeholder="Gruppe wählen" data={options?.groups ?? []} value={group}
            onChange={setGroup} />
        )}
        {scope === 'projekt' && (
          <Select label="Projekt" placeholder="Projekt wählen" data={projectItems} value={project} onChange={setProject}
            searchable />
        )}
        <div style={{ fontSize: 13, color: 'var(--d-muted)' }}>
          {note && `${note} `}Gespeichert wird nur die Suche. Alle sehen darin nur die Dateien, die sie auf dem NAS öffnen dürfen.
        </div>
        {error && (
          <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>
            {error}
          </div>
        )}
        <button type="submit" className="primary-button" disabled={busy || missing}>
          {busy ? 'Speichern …' : 'Speichern'}
        </button>
      </form>
    </Modal>
  );
}
