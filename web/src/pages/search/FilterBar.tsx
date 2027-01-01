/**
 * The filter dropdowns under the search bar: Art (files, norms, 3D, images, projects, plans; spec board "Karten"),
 * Dateityp, Projekt, Quelle, Tag and Geändert (year). Each is a pill that opens a
 * menu. An applied filter turns the pill green (Waldgrün = what is applied) and names its value.
 *
 * Projekt and Normen are left out when their area is switched off under System › Funktionen; Projekt takes the
 * office's name for projects (Mandant, Liegenschaft …).
 *
 * Dateityp, Projekt and Quelle offer what the index has, whatever is searched (/api/search/options, which lists only what
 * the person may see; Dateityp only types whose content is read). With a search on the page (`found`) each value has the number of files it found. The values live in the address (see filters.ts), so the page passes them in and
 * gets changes back through `onChange`.
 */
import { Checkbox, Menu, Popover, TextInput } from '@mantine/core';
import { useState, type ReactNode } from 'react';
import type { FoundChoices, SearchOptions } from '../../api';
import { formatNumber } from '../../format';
import { useFeatures, type Labels } from '../../features';
import type { Tag } from '../tags/api';
import { ART_KINDS, typeFitsArt, typeOf, typesIn, type Filters } from './filters';

/** More projects or tags than this: the menu gets a search box. */
const SEARCH_FROM = 8;

export function FilterBar({ filters, options, found = null, onChange, onOpen, withArt = true }: {
  filters: Filters;
  options: SearchOptions | null;
  /** What the search on the page found; null without one. */
  found?: FoundChoices | null;
  /** False on the search page, where the tabs (ResultTabs.tsx) choose the Art. */
  withArt?: boolean;
  /** Changed values only; null removes a filter. */
  onChange: (changes: Partial<Filters>) => void;
  /** A menu with choices from the index opens: a good moment to load them again. */
  onOpen?: () => void;
}) {
  const { areas, labels } = useFeatures();
  const projects = options?.projects ?? [];
  const sources = options?.sources ?? [];
  const years = options?.years ?? [];
  const tags = options?.tags ?? [];
  const tagNames = tags.filter((t) => filters.tag.includes(t.id)).map((t) => t.name);
  const chosenTypes = filters.typ.flatMap((k) => typeOf(k) ?? []);
  const indexTypes = typesIn(options?.ext ?? []);
  // A chosen value stays listed when the index has no files of it any more, so it can be taken off again.
  const typeChoices = [...indexTypes.filter((f) => typeFitsArt(f, filters.art) || filters.typ.includes(f.key)),
    ...chosenTypes.filter((f) => !indexTypes.some((x) => x.key === f.key))]
    .map((f) => ({ ...f, hits: found ? filesOf(f.ext, found.ext) : null }));
  const sourceChoices = withHits(sources, found?.sources);
  const projectChoices = withHits(projects.filter((p) => p.files !== false || filters.projekt.includes(p.id)), found?.projects);
  const projectNames = projectChoices.filter((p) => filters.projekt.includes(p.id))
    .map((p) => (filters.projekt.length === 1 ? `${p.number} ${p.name}` : p.number));
  const typeLabels = chosenTypes.map((f) => f.label);
  const sourceNames = sources.filter((x) => filters.quelle.includes(x.id)).map((x) => x.name);
  const toggle = (list: string[], value: string) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);
  const any = filters.projekt.length || filters.typ.length || filters.quelle.length || filters.tag.length || filters.jahr || filters.ordner
    || (withArt && (filters.normen || filters.art));
  // "Nur in: 2205_MFH_Lindenhof › 03_Bauprojekt": the last two folders are enough to know where you are.
  const folderLabel = filters.ordner ? filters.ordner.split('/').filter(Boolean).slice(-2).join(' › ') : null;

  return (
    <div className="filter-bar" role="group" aria-label="Filter">
      {filters.ordner && (
        <>
          <button type="button" className="filter-pill on" title={`Nur im Ordner ${filters.ordner}. Klick entfernt den Filter.`}
            onClick={() => onChange({ ordner: null, unterordner: true })}>
            Nur in: {folderLabel} <span aria-hidden>×</span>
          </button>
          <button type="button" className="filter-pill" aria-pressed={filters.unterordner}
            onClick={() => onChange({ unterordner: !filters.unterordner })}>
            mit Unterordnern {filters.unterordner ? '✓' : ''}
          </button>
        </>
      )}
      {withArt && (
        <ArtMenu value={filters.art} legacyNorms={filters.normen} data={options?.kinds ?? []}
          onApply={(art) => onChange({ art, normen: null })} />
      )}

      <FilterMenu name="Dateityp" value={summary(typeLabels)} keepOpen onOpen={onOpen}>
        <Menu.Item onClick={() => onChange({ typ: [] })} rightSection={filters.typ.length === 0 ? '✓' : null}>Alle Typen</Menu.Item>
        <Menu.Divider />
        <div style={{ maxHeight: 340, overflowY: 'auto' }}>
        {typeChoices.map((f) => (
          <Choice key={f.key} on={filters.typ.includes(f.key)} hits={f.hits} onClick={() => onChange({ typ: toggle(filters.typ, f.key) })}>
            {f.label}
          </Choice>
        ))}
        </div>
        {typeChoices.length === 0 && <Menu.Label>{options ? 'Keine Dateien im Index' : 'Liste nicht geladen'}</Menu.Label>}
      </FilterMenu>

      {areas.projects && (
        <ProjectMenu value={filters.projekt} label={summary(projectNames) ?? (filters.projekt.length ? labels.project : null)}
          projects={projectChoices} labels={labels} onToggle={(id) => onChange({ projekt: toggle(filters.projekt, id) })}
          onClear={() => onChange({ projekt: [] })} onOpen={onOpen} />
      )}

      <FilterMenu name="Quelle" value={summary(sourceNames) ?? (filters.quelle.length ? `${filters.quelle.length}` : null)} keepOpen onOpen={onOpen}>
        <Menu.Item onClick={() => onChange({ quelle: [] })} rightSection={filters.quelle.length === 0 ? '✓' : null}>Alle Quellen</Menu.Item>
        <Menu.Divider />
        {sourceChoices.map((x) => (
          <Choice key={x.id} on={filters.quelle.includes(x.id)} hits={x.hits} onClick={() => onChange({ quelle: toggle(filters.quelle, x.id) })}>
            {x.name}
          </Choice>
        ))}
        {sourceChoices.length === 0 && <Menu.Label>Keine Quellen</Menu.Label>}
      </FilterMenu>

      {(tags.length > 0 || filters.tag.length > 0) && (
        <TagMenu value={filters.tag} label={summary(tagNames) ?? (filters.tag.length ? `${filters.tag.length}` : null)} tags={tags}
          onToggle={(id) => onChange({ tag: toggle(filters.tag, id) })} onClear={() => onChange({ tag: [] })} onOpen={onOpen} />
      )}

      {(years.length > 0 || filters.jahr) && (
        <FilterMenu name="Geändert" value={filters.jahr}>
          <Menu.Item onClick={() => onChange({ jahr: null })} rightSection={!filters.jahr ? '✓' : null}>Alle Jahre</Menu.Item>
          {years.length > 2 && (
            <Menu.Item onClick={() => onChange({ jahr: `${years[0] - 1}-${years[0]}` })}
              rightSection={filters.jahr === `${years[0] - 1}-${years[0]}` ? '✓' : null}>
              Letzte 2 Jahre
            </Menu.Item>
          )}
          <Menu.Divider />
          <div style={{ maxHeight: 260, overflowY: 'auto' }}>
            {years.map((y) => (
              <Menu.Item key={y} onClick={() => onChange({ jahr: String(y) })} rightSection={filters.jahr === String(y) ? '✓' : null}>
                {y}
              </Menu.Item>
            ))}
          </div>
          <Menu.Label>Datum der Datei (zuletzt geändert)</Menu.Label>
        </FilterMenu>
      )}

      {any ? (
        <button type="button" className="filter-reset"
          onClick={() => onChange({ projekt: [], typ: [], quelle: [], tag: [], jahr: null, normen: null, art: null, ordner: null, unterordner: true })}>
          Filter zurücksetzen
        </button>
      ) : null}
    </div>
  );
}

/** Files with one of these endings; null when some were found but not counted. */
function filesOf(endings: string[], counts: FoundChoices['ext']): number | null {
  const some = endings.filter((e) => e in counts);
  return some.some((e) => counts[e] === null) ? null : some.reduce((n, e) => n + (counts[e] ?? 0), 0);
}

/** The values with the number of files the search found; null without a search or a number. */
function withHits<T extends { id: string }>(all: T[], found?: { id: string; hits: number | null }[]) {
  return all.map((x) => ({ ...x, hits: found ? (found.find((f) => f.id === x.id) ?? { hits: 0 }).hits : null }));
}

/** One value to tick in a menu, with its number of files when known. */
function Choice({ on, hits, onClick, children }: { on: boolean; hits?: number | null; onClick: () => void; children: ReactNode }) {
  return (
    <Menu.Item onClick={onClick}
      rightSection={<span className="choice-end">{hits != null && <span className="choice-count">{formatNumber(hits)}</span>}
        <span className="choice-tick">{on ? '✓' : ''}</span></span>}>
      {children}
    </Menu.Item>
  );
}

/** "PDF", "PDF, Word", "PDF +2"; null for none. */
function summary(labels: string[]): string | null {
  if (labels.length === 0) return null;
  if (labels.length <= 2) return labels.join(', ');
  return `${labels[0]} +${labels.length - 1}`;
}

/** A pill with a menu. Neutral when nothing is applied, green with the value when it is. */
function FilterMenu({ name, value, keepOpen = false, onOpen, children }: {
  name: string;
  value: string | null;
  /** For lists where you tick several values. */
  keepOpen?: boolean;
  onOpen?: () => void;
  children: ReactNode;
}) {
  return (
    <Menu position="bottom-start" closeOnItemClick={!keepOpen} onOpen={onOpen} shadow="md" radius="md">
      <Menu.Target>
        <button type="button" className={value ? 'filter-pill on' : 'filter-pill'} aria-label={value ? `${name}: ${value}` : name}>
          {value ? <>{name}: <b>{value}</b></> : name}
          <span className="caret" aria-hidden>▾</span>
        </button>
      </Menu.Target>
      <Menu.Dropdown miw={200}>{children}</Menu.Dropdown>
    </Menu>
  );
}

function ProjectMenu({ value, label, projects, labels, onToggle, onClear, onOpen }: {
  value: string[];
  label: string | null;
  projects: (SearchOptions['projects'][number] & { hits?: number | null })[];
  labels: Labels;
  onToggle: (id: string) => void;
  onClear: () => void;
  onOpen?: () => void;
}) {
  const [find, setFind] = useState('');
  const f = find.trim().toLowerCase();
  const shown = f ? projects.filter((p) => `${p.number} ${p.name}`.toLowerCase().includes(f)) : projects;
  return (
    <FilterMenu name={labels.project} value={label} keepOpen onOpen={onOpen}>
      {projects.length > SEARCH_FROM && (
        <TextInput size="xs" placeholder={`${labels.project} suchen`} value={find} aria-label={`${labels.project} suchen`}
          onChange={(e) => setFind(e.currentTarget.value)} onKeyDown={(e) => e.stopPropagation()} mb={4} />
      )}
      <Menu.Item onClick={() => onClear()} rightSection={value.length === 0 ? '✓' : null}>Alle {labels.projects}</Menu.Item>
      <Menu.Divider />
      <div style={{ maxHeight: 300, overflowY: 'auto' }}>
        {shown.map((p) => (
          <Choice key={p.id} on={value.includes(p.id)} hits={p.hits} onClick={() => onToggle(p.id)}>
            <span className="pnr">{p.number}</span> {p.name}
            {p.status !== 'aktiv' && <span style={{ color: 'var(--d-faint)' }}> · {p.status}</span>}
          </Choice>
        ))}
        {shown.length === 0 && <Menu.Label>{projects.length ? 'Nichts gefunden' : `Keine ${labels.projects}`}</Menu.Label>}
      </div>
    </FilterMenu>
  );
}

/** The tag tree, indented. A tag also finds the files of the tags below it. */
function TagMenu({ value, label, tags, onToggle, onClear, onOpen }: {
  value: string[];
  label: string | null;
  tags: Tag[];
  onToggle: (id: string) => void;
  onClear: () => void;
  onOpen?: () => void;
}) {
  const [find, setFind] = useState('');
  const f = find.trim().toLowerCase();
  const shown = f ? tags.filter((t) => t.path.toLowerCase().includes(f)) : tags;
  return (
    <FilterMenu name="Tag" value={label} keepOpen onOpen={onOpen}>
      {(tags.length > SEARCH_FROM || find) && (
        <TextInput size="xs" placeholder="Tag suchen" value={find} aria-label="Tag suchen"
          onChange={(e) => setFind(e.currentTarget.value)} onKeyDown={(e) => e.stopPropagation()} mb={4} />
      )}
      <Menu.Item onClick={onClear} rightSection={value.length === 0 ? '✓' : null}>Alle Tags</Menu.Item>
      <Menu.Divider />
      <div style={{ maxHeight: 300, overflowY: 'auto' }}>
        {shown.map((t) => (
          <Choice key={t.id} on={value.includes(t.id)} onClick={() => onToggle(t.id)}>
            <span title={t.path} style={{ paddingLeft: f ? 0 : t.level * 14 }}>{f ? t.path : t.name}</span>
          </Choice>
        ))}
        {shown.length === 0 && <Menu.Label>Nichts gefunden</Menu.Label>}
      </div>
    </FilterMenu>
  );
}

/**
 * Art: tick kinds, then "Anwenden" (board "Karten"). Counts are the results of each kind in the current answer.
 * All ticked is the same as no filter.
 */
function ArtMenu({ value, legacyNorms, data, onApply }: {
  value: string[] | null;
  /** Public data parts with their own search that are on (board "Idee 17"), listed below the file kinds. */
  data: { key: string; name: string }[];
  /** An older address with normen=aus or nur and no art: shown as the matching ticks. */
  legacyNorms: Filters['normen'];
  onApply: (art: string[] | null) => void;
}) {
  // System › Funktionen: no Normen or Projekte kind when that area is off; Projekte takes the office's name.
  const { areas, labels: names } = useFeatures();
  const fileKinds = ART_KINDS.filter((k) => (k.key !== 'normen' || areas.norms) && (k.key !== 'projekte' || areas.projects))
    .map((k) => (k.key === 'projekte' ? { ...k, label: names.projects } : k));
  const kinds: { key: string; label: string; hint?: string; data?: boolean }[] = [
    ...fileKinds, ...data.map((d) => ({ key: d.key, label: d.name, data: true }))];
  const all = kinds.map((k) => k.key);
  const current = value ?? (legacyNorms === 'aus' ? all.filter((k) => k !== 'normen') : legacyNorms === 'nur' ? ['normen'] : all);
  const [opened, setOpened] = useState(false);
  const [draft, setDraft] = useState<string[]>(current);
  const [find, setFind] = useState('');
  const applied = all.some((k) => !current.includes(k));
  const labels = kinds.filter((k) => current.includes(k.key)).map((k) => (k.data ? k.label : k.label.replace('3D-Modelle', '3D').replace(/en$/, '')));
  const shown = kinds.filter((k) => k.label.toLowerCase().includes(find.trim().toLowerCase()));
  const open = (o: boolean) => {
    if (o) {
      setDraft(current);
      setFind('');
    }
    setOpened(o);
  };
  return (
    <Popover opened={opened} onChange={open} position="bottom-start" shadow="md" radius="md" width={340} trapFocus hideDetached={false}>
      <Popover.Target>
        <button type="button" className={applied ? 'filter-pill on' : 'filter-pill'} onClick={() => open(!opened)}
          aria-label={applied ? `Art: ${labels.join(', ')}` : 'Art'} aria-expanded={opened}>
          {applied ? <>Art: <b>{summary(labels)}</b></> : 'Art'}
          <span className="caret" aria-hidden>{opened ? '▴' : '▾'}</span>
        </button>
      </Popover.Target>
      <Popover.Dropdown p={0} className="art-menu">
        <div style={{ padding: '10px 12px 6px' }}>
          <TextInput size="sm" placeholder="Art suchen …" aria-label="Art suchen" value={find}
            onChange={(e) => setFind(e.currentTarget.value)} />
        </div>
        <div style={{ padding: '2px 4px' }}>
          {shown.map((k, i) => (
            <div key={k.key}>
            {k.data && !shown[i - 1]?.data && <div className="art-group">Daten aus Bund und Kantonen</div>}
            <label className="art-row">
              <Checkbox size="sm" checked={draft.includes(k.key)} aria-label={k.label}
                onChange={() => setDraft((d) => (d.includes(k.key) ? d.filter((x) => x !== k.key) : [...d, k.key]))} />
              <span style={{ flex: 1 }}>
                {k.label}
                {k.hint && <span className="art-hint">{k.hint}</span>}
              </span>
            </label>
            </div>
          ))}
        </div>
        <div className="art-foot">
          <button type="button" className="link-button" onClick={() => setDraft(all)}>Alle</button>
          <button type="button" className="link-button" onClick={() => setDraft([])}>Keine</button>
          <span style={{ flex: 1 }} />
          <button type="button" className="primary-button" disabled={draft.length === 0}
            onClick={() => {
              onApply(all.every((k) => draft.includes(k)) ? null : all.filter((k) => draft.includes(k)));
              setOpened(false);
            }}>
            Anwenden
          </button>
        </div>
      </Popover.Dropdown>
    </Popover>
  );
}
