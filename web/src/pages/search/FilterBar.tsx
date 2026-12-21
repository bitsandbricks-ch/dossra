/**
 * The filter dropdowns under the search bar: Art, Dateityp, Projekt, Quelle, Geändert (year) and Normen. Each is a pill that opens a
 * menu. An applied filter turns the pill green (Waldgrün = what is applied) and names its value.
 *
 * The choices come from /api/search/options, which lists only what the person may see. The values live in the
 * address (see filters.ts), so the page passes them in and gets changes back through `onChange`.
 */
import { Menu, TextInput } from '@mantine/core';
import { useState, type ReactNode } from 'react';
import type { SearchOptions } from '../../api';
import { ART_FILES, NORM_MODES, TYPE_FILTERS, type Filters } from './filters';

/** More projects than this: the menu gets a search box. */
const PROJECT_SEARCH_FROM = 8;

export function FilterBar({ filters, options, onChange }: {
  filters: Filters;
  options: SearchOptions | null;
  /** Changed values only; null removes a filter. */
  onChange: (changes: Partial<Filters>) => void;
}) {
  const projects = options?.projects ?? [];
  const sources = options?.sources ?? [];
  const years = options?.years ?? [];
  const project = projects.find((p) => p.id === filters.projekt);
  const typeLabels = TYPE_FILTERS.filter((f) => filters.typ.includes(f.key)).map((f) => f.label);
  const sourceNames = sources.filter((x) => filters.quelle.includes(x.id)).map((x) => x.name);
  const toggle = (list: string[], value: string) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);
  const kinds = options?.kinds ?? [];
  const artLabels = [{ key: ART_FILES, name: 'Dateien und Normen' }, ...kinds]
    .filter((k) => filters.art.includes(k.key)).map((k) => k.name);
  const any = filters.projekt || filters.typ.length || filters.quelle.length || filters.jahr || filters.normen || filters.art.length;

  return (
    <div className="filter-bar" role="group" aria-label="Filter">
      {/* Art: the office's files, or public data with its own search (board "Idee 17"). Only with data parts on. */}
      {(kinds.length > 0 || filters.art.length > 0) && (
        <FilterMenu name="Art" value={summary(artLabels)} keepOpen>
          <Menu.Item onClick={() => onChange({ art: [] })} rightSection={filters.art.length === 0 ? '✓' : null}>Alles</Menu.Item>
          <Menu.Divider />
          {[{ key: ART_FILES, name: 'Dateien und Normen' }, ...kinds].map((k) => (
            <Menu.Item key={k.key} onClick={() => onChange({ art: toggle(filters.art, k.key) })}
              rightSection={filters.art.includes(k.key) ? '✓' : null}>
              {k.name}
            </Menu.Item>
          ))}
          <Menu.Label>Daten aus Bund und Kantonen, unter System › Funktionen</Menu.Label>
        </FilterMenu>
      )}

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

      <ProjectMenu value={filters.projekt} label={project ? `${project.number} ${project.name}` : filters.projekt ? 'Projekt' : null}
        projects={projects} onChange={(projekt) => onChange({ projekt })} />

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

      <FilterMenu name="Normen" value={filters.normen ? NORM_MODES.find((m) => m.key === filters.normen)!.label : null}>
        {NORM_MODES.map((m) => (
          <Menu.Item key={m.key ?? 'alle'} onClick={() => onChange({ normen: m.key })}
            rightSection={filters.normen === m.key ? '✓' : null}>
            {m.label}
          </Menu.Item>
        ))}
        <Menu.Label>Normen sind nur als Verweis im Register.</Menu.Label>
      </FilterMenu>

      {any ? (
        <button type="button" className="filter-reset"
          onClick={() => onChange({ projekt: null, typ: [], quelle: [], jahr: null, normen: null, art: [] })}>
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

function ProjectMenu({ value, label, projects, onChange }: {
  value: string | null;
  label: string | null;
  projects: SearchOptions['projects'];
  onChange: (id: string | null) => void;
}) {
  const [find, setFind] = useState('');
  const f = find.trim().toLowerCase();
  const shown = f ? projects.filter((p) => `${p.number} ${p.name}`.toLowerCase().includes(f)) : projects;
  return (
    <FilterMenu name="Projekt" value={label}>
      {projects.length > PROJECT_SEARCH_FROM && (
        <TextInput size="xs" placeholder="Projekt suchen" value={find} aria-label="Projekt suchen"
          onChange={(e) => setFind(e.currentTarget.value)} onKeyDown={(e) => e.stopPropagation()} mb={4} />
      )}
      <Menu.Item onClick={() => onChange(null)} rightSection={!value ? '✓' : null}>Alle Projekte</Menu.Item>
      <Menu.Divider />
      <div style={{ maxHeight: 300, overflowY: 'auto' }}>
        {shown.map((p) => (
          <Menu.Item key={p.id} onClick={() => onChange(p.id)} rightSection={p.id === value ? '✓' : null}>
            <span className="pnr">{p.number}</span> {p.name}
            {p.status !== 'aktiv' && <span style={{ color: 'var(--d-faint)' }}> · {p.status}</span>}
          </Menu.Item>
        ))}
        {shown.length === 0 && <Menu.Label>{projects.length ? 'Kein Projekt gefunden' : 'Keine Projekte'}</Menu.Label>}
      </div>
    </FilterMenu>
  );
}
