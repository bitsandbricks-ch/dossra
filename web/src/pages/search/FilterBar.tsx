/**
 * The filter dropdowns under the search bar: Art (files, norms, 3D, images, projects, plans; spec board "Karten"),
 * Dateityp, Projekt, Quelle and Geändert (year). Each is a pill that opens a
 * menu. An applied filter turns the pill green (Waldgrün = what is applied) and names its value.
 *
 * Projekt and Normen are left out when their area is switched off under System › Funktionen; Projekt takes the
 * office's name for projects (Mandant, Liegenschaft …).
 *
 * The choices come from /api/search/options, which lists only what the person may see. The values live in the
 * address (see filters.ts), so the page passes them in and gets changes back through `onChange`.
 */
import { Checkbox, Menu, Popover, TextInput } from '@mantine/core';
import { useState, type ReactNode } from 'react';
import type { SearchOptions } from '../../api';
import { useFeatures, type Labels } from '../../features';
import { ART_KINDS, TYPE_FILTERS, type Filters } from './filters';

/** More projects than this: the menu gets a search box. */
const PROJECT_SEARCH_FROM = 8;

export function FilterBar({ filters, options, onChange, counts }: {
  filters: Filters;
  options: SearchOptions | null;
  /** Results per Art kind in the current answer, for the Art menu. */
  counts?: Record<string, number> | null;
  /** Changed values only; null removes a filter. */
  onChange: (changes: Partial<Filters>) => void;
}) {
  const { areas, labels } = useFeatures();
  const projects = options?.projects ?? [];
  const sources = options?.sources ?? [];
  const years = options?.years ?? [];
  const project = projects.find((p) => p.id === filters.projekt);
  const typeLabels = TYPE_FILTERS.filter((f) => filters.typ.includes(f.key)).map((f) => f.label);
  const sourceNames = sources.filter((x) => filters.quelle.includes(x.id)).map((x) => x.name);
  const toggle = (list: string[], value: string) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);
  const any = filters.projekt || filters.typ.length || filters.quelle.length || filters.jahr || filters.normen || filters.art
    || filters.ordner;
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
      <ArtMenu value={filters.art} legacyNorms={filters.normen} counts={counts ?? null} data={options?.kinds ?? []}
        onApply={(art) => onChange({ art, normen: null })} />

      <FilterMenu name="Dateityp" value={summary(typeLabels)} keepOpen>
        <Menu.Item onClick={() => onChange({ typ: [] })} rightSection={filters.typ.length === 0 ? '✓' : null}>Alle Typen</Menu.Item>
        <Menu.Divider />
        {TYPE_FILTERS.map((f) => (
          <Menu.Item key={f.key} onClick={() => onChange({ typ: toggle(filters.typ, f.key) })}
            rightSection={filters.typ.includes(f.key) ? '✓' : null}>
            {f.label}
          </Menu.Item>
        ))}
      </FilterMenu>

      {areas.projects && (
        <ProjectMenu value={filters.projekt} label={project ? `${project.number} ${project.name}` : filters.projekt ? labels.project : null}
          projects={projects} labels={labels} onChange={(projekt) => onChange({ projekt })} />
      )}

      {(
        <FilterMenu name="Quelle" value={summary(sourceNames) ?? (filters.quelle.length ? `${filters.quelle.length}` : null)} keepOpen>
          <Menu.Item onClick={() => onChange({ quelle: [] })} rightSection={filters.quelle.length === 0 ? '✓' : null}>Alle Quellen</Menu.Item>
          <Menu.Divider />
          {sources.map((x) => (
            <Menu.Item key={x.id} onClick={() => onChange({ quelle: toggle(filters.quelle, x.id) })}
              rightSection={filters.quelle.includes(x.id) ? '✓' : null}>
              {x.name}
            </Menu.Item>
          ))}
        </FilterMenu>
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
          onClick={() => onChange({ projekt: null, typ: [], quelle: [], jahr: null, normen: null, art: null, ordner: null, unterordner: true })}>
          Filter zurücksetzen
        </button>
      ) : null}
    </div>
  );
}

/** "PDF", "PDF, Word", "PDF +2"; null for none. */
function summary(labels: string[]): string | null {
  if (labels.length === 0) return null;
  if (labels.length <= 2) return labels.join(', ');
  return `${labels[0]} +${labels.length - 1}`;
}

/** A pill with a menu. Neutral when nothing is applied, green with the value when it is. */
function FilterMenu({ name, value, keepOpen = false, children }: {
  name: string;
  value: string | null;
  /** For lists where you tick several values. */
  keepOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <Menu position="bottom-start" closeOnItemClick={!keepOpen} shadow="md" radius="md">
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

function ProjectMenu({ value, label, projects, labels, onChange }: {
  value: string | null;
  label: string | null;
  projects: SearchOptions['projects'];
  labels: Labels;
  onChange: (id: string | null) => void;
}) {
  const [find, setFind] = useState('');
  const f = find.trim().toLowerCase();
  const shown = f ? projects.filter((p) => `${p.number} ${p.name}`.toLowerCase().includes(f)) : projects;
  return (
    <FilterMenu name={labels.project} value={label}>
      {projects.length > PROJECT_SEARCH_FROM && (
        <TextInput size="xs" placeholder={`${labels.project} suchen`} value={find} aria-label={`${labels.project} suchen`}
          onChange={(e) => setFind(e.currentTarget.value)} onKeyDown={(e) => e.stopPropagation()} mb={4} />
      )}
      <Menu.Item onClick={() => onChange(null)} rightSection={!value ? '✓' : null}>Alle {labels.projects}</Menu.Item>
      <Menu.Divider />
      <div style={{ maxHeight: 300, overflowY: 'auto' }}>
        {shown.map((p) => (
          <Menu.Item key={p.id} onClick={() => onChange(p.id)} rightSection={p.id === value ? '✓' : null}>
            <span className="pnr">{p.number}</span> {p.name}
            {p.status !== 'aktiv' && <span style={{ color: 'var(--d-faint)' }}> · {p.status}</span>}
          </Menu.Item>
        ))}
        {shown.length === 0 && <Menu.Label>{projects.length ? 'Nichts gefunden' : `Keine ${labels.projects}`}</Menu.Label>}
      </div>
    </FilterMenu>
  );
}

/**
 * Art: tick kinds, then "Anwenden" (board "Karten"). Counts are the results of each kind in the current answer.
 * All ticked is the same as no filter.
 */
function ArtMenu({ value, legacyNorms, counts, data, onApply }: {
  value: string[] | null;
  /** Public data parts with their own search that are on (board "Idee 17"), listed below the file kinds. */
  data: { key: string; name: string }[];
  /** An older address with normen=aus or nur and no art: shown as the matching ticks. */
  legacyNorms: Filters['normen'];
  counts: Record<string, number> | null;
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
              {counts && !k.data && <span className="art-count">{counts[k.key] ?? 0}</span>}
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
