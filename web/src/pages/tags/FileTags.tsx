/**
 * The tags of one file, with × to take one off and a field to add one: on the file page and in the search side panel.
 * The field lists the office's tags; text that is no tag yet can be created, with its levels ("Projekt > Phase > Plan").
 * Tags are kept in Dossra only, the file on the NAS stays as it is.
 */
import { Combobox, TextInput, useCombobox } from '@mantine/core';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import { useSearchPath } from '../../shell/nav';
import { createTag, listTags, tagFile, tagHref, tagPath, untagFile, type Tag, type TagRef } from './api';
import './tags.css';

const NEW = 'new';
/** More would not fit; typing narrows the list. */
const MAX_SHOWN = 50;

export function FileTags({ fileId, tags }: { fileId: string; tags: TagRef[] }) {
  const searchPath = useSearchPath();
  const [on, setOn] = useState(tags);
  const [all, setAll] = useState<Tag[]>([]);
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const combobox = useCombobox({ onDropdownClose: () => combobox.resetSelectedOption() });
  useEffect(() => setOn(tags), [tags]);

  const path = tagPath(typed);
  const find = path.toLowerCase();
  const matches = all.filter((t) => !on.some((x) => x.id === t.id) && t.path.toLowerCase().includes(find));
  const isNew = path !== '' && !all.some((t) => t.path.toLowerCase() === find);

  const open = () => {
    combobox.openDropdown();
    // Again each time: others add tags too.
    listTags().then((list) => {
      setAll(list);
      setLoadFailed(false);
    }, () => setLoadFailed(true));
  };

  async function run(change: () => Promise<TagRef[]>) {
    setBusy(true);
    setError(null);
    try {
      setOn(await change());
      setTyped('');
      combobox.closeDropdown();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
    }
  }
  const add = (value: string) => run(async () => tagFile(value === NEW ? (await createTag(typed)).id : value, fileId));

  return (
    <section className="file-tags" aria-label="Tags">
      <div className="file-label">Tags</div>
      {on.length > 0 && (
        <ul>
          {on.map((t) => (
            <li key={t.id} className="file-tag">
              <Link to={tagHref(t.id, searchPath)} title={`Alle Dateien mit «${t.path}»`}>{t.path}</Link>
              <button type="button" aria-label={`Tag ${t.path} entfernen`} title="Entfernen" disabled={busy}
                onClick={() => void run(() => untagFile(t.id, fileId))}>×</button>
            </li>
          ))}
        </ul>
      )}
      <Combobox store={combobox} onOptionSubmit={(v) => void add(v)}>
        <Combobox.Target>
          <TextInput size="xs" value={typed} disabled={busy} aria-label="Tag hinzufügen" placeholder="Tag hinzufügen, z. B. Phase > Plan"
            onChange={(e) => {
              setTyped(e.currentTarget.value);
              combobox.openDropdown();
              combobox.updateSelectedOptionIndex();
            }}
            onFocus={open} onBlur={() => combobox.closeDropdown()} />
        </Combobox.Target>
        <Combobox.Dropdown>
          <Combobox.Options mah={260} style={{ overflowY: 'auto' }}>
            {matches.slice(0, MAX_SHOWN).map((t) => <Combobox.Option key={t.id} value={t.id}>{t.path}</Combobox.Option>)}
            {isNew && <Combobox.Option value={NEW}>«{path}» neu anlegen</Combobox.Option>}
            {matches.length === 0 && !isNew && !(loadFailed && all.length === 0) && (
              <Combobox.Empty>{all.length ? 'Diesen Tag hat die Datei schon.' : 'Noch keine Tags. Tipp einen Namen ein.'}</Combobox.Empty>
            )}
          </Combobox.Options>
        </Combobox.Dropdown>
      </Combobox>
      {(error || loadFailed) && (
        <div role="alert" className="file-tags-error">{error ?? 'Die Liste der Tags konnte nicht geladen werden.'}</div>
      )}
    </section>
  );
}
