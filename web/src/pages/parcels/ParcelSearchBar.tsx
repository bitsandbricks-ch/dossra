/**
 * The search bar on Grundstücke (board "Idee 16"): the same 44 px field as everywhere, but it searches parcels, and
 * the pills under it are Kanton, Gemeinde, Zone, Fläche, Baujahr and "Mit Projekt von uns". An applied filter is a
 * green pill with × to remove it; a free one opens its menu (▾). Values live in the address (see api.ts).
 */
import { Button, Group, Menu, Popover, TextInput } from '@mantine/core';
import { useHotkeys } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { parcelFilterParams, parcelOptions, rangeLabel, readParcelFilters, type ParcelFilters, type ParcelOptions } from './api';

export function ParcelSearchBar() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const q = params.get('q') ?? '';
  const filters = readParcelFilters(params);
  const [draft, setDraft] = useState(q);
  const [options, setOptions] = useState<ParcelOptions | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => setDraft(q), [q]);
  useEffect(() => {
    parcelOptions().then(setOptions, () => setOptions(null));
  }, [q]); // an online lookup can add a canton or municipality

  const focus = () => {
    input.current?.focus();
    input.current?.select();
  };
  useHotkeys([['mod+K', focus]], []);
  useHotkeys([['/', focus]]);

  function go(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    next.delete('sel');
    navigate({ pathname: '/grundstuecke', search: next.toString() }); // also from a parcel's own page
  }
  const change = (f: Partial<ParcelFilters>) => go(parcelFilterParams(f));

  function submit(e: FormEvent) {
    e.preventDefault();
    go({ q: draft.trim() || null });
  }

  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const places = (options?.municipalities ?? []).filter((m) => !filters.kanton.length || filters.kanton.includes(m.canton));

  return (
    <div className="searchbar parcel-searchbar">
      <form role="search" onSubmit={submit} className="searchbar-form">
        <div className="searchbar-field">
          <IconSearch size={18} stroke={1.8} aria-hidden className="searchbar-icon" />
          <input ref={input} id="q" className="searchbar-input" value={draft} onChange={(e) => setDraft(e.currentTarget.value)}
            placeholder="Adresse, Parzelle, E-GRID, EGID oder Koordinate" aria-label="Grundstück suchen" autoComplete="off"
            spellCheck={false} autoFocus={!q} />
          <SearchHelp />
          <kbd className="searchbar-kbd" aria-hidden>⌘K</kbd>
        </div>
      </form>
      <div className="filter-bar" role="group" aria-label="Filter">
        <Pill name="Kanton" value={filters.kanton.join(', ') || null} onClear={() => change({ kanton: [] })} keepOpen>
          <div style={{ maxHeight: 300, overflowY: 'auto' }}>
            {(options?.cantons ?? []).map((c) => (
              <Menu.Item key={c.value} onClick={() => change({ kanton: toggle(filters.kanton, c.value) })}
                rightSection={filters.kanton.includes(c.value) ? '✓' : c.count > 0 && <span className="count">{c.count}</span>}>
                {c.value}
              </Menu.Item>
            ))}
          </div>
        </Pill>
        <Pill name="Gemeinde" value={summary(filters.gemeinde)} onClear={() => change({ gemeinde: [] })} keepOpen>
          <div style={{ maxHeight: 300, overflowY: 'auto' }}>
            {places.map((m) => (
              <Menu.Item key={`${m.canton}-${m.value}`} onClick={() => change({ gemeinde: toggle(filters.gemeinde, m.value) })}
                rightSection={filters.gemeinde.includes(m.value) ? '✓' : <span className="count">{m.count}</span>}>
                {m.value} <span className="muted">{m.canton}</span>
              </Menu.Item>
            ))}
          </div>
          {!places.length && <Menu.Label>Keine Gemeinde</Menu.Label>}
        </Pill>
        <Pill name="Zone" value={filters.zone.join(', ') || null} onClear={() => change({ zone: [] })} keepOpen>
          {(options?.zones ?? []).map((z) => (
            <Menu.Item key={z.value} onClick={() => change({ zone: toggle(filters.zone, z.value) })}
              rightSection={filters.zone.includes(z.value) ? '✓' : <span className="count">{z.count}</span>}>
              {z.value}
            </Menu.Item>
          ))}
          <Menu.Label>Zonen aus dem ÖREB-Kataster der Gemeinde</Menu.Label>
        </Pill>
        <RangePill name="Fläche" unit="m²" value={filters.flaeche} onChange={(flaeche) => change({ flaeche })}
          presets={[['bis 800 m²', '-800'], ['800–2000 m²', '800-2000'], ['über 2000 m²', '2000-']]} />
        <RangePill name="Baujahr" value={filters.baujahr} onChange={(baujahr) => change({ baujahr })}
          presets={[['vor 1950', '-1949'], ['1950–1979', '1950-1979'], ['1980–1999', '1980-1999'], ['ab 2000', '2000-']]} />
        <Pill name="Mit Projekt von uns" label={filters.projekt === 'ohne' ? 'Ohne Projekt von uns' : 'Mit Projekt von uns'}
          value={filters.projekt ? '' : null} onClear={() => change({ projekt: null })}>
          <Menu.Item onClick={() => change({ projekt: 'mit' })}>Nur mit Projekt von uns</Menu.Item>
          <Menu.Item onClick={() => change({ projekt: 'ohne' })}>Nur ohne Projekt von uns</Menu.Item>
        </Pill>
        <span className="filter-spacer" />
        <span className="parcel-module">Erweiterung "Grundstücke und Gebäude"</span>
      </div>
    </div>
  );
}

function summary(list: string[]): string | null {
  if (!list.length) return null;
  return list.length <= 2 ? list.join(', ') : `${list[0]} +${list.length - 1}`;
}

/**
 * A filter pill. Free: "Zone ▾" opens the menu. Applied: "Zone: W2, W3 ×" in green; × removes the filter, the text
 * opens the menu to change it. `value === ''` shows the label alone (for yes/no filters).
 */
function Pill({ name, label, value, onClear, keepOpen = false, children }: {
  name: string;
  label?: string;
  value: string | null;
  onClear: () => void;
  keepOpen?: boolean;
  children: ReactNode;
}) {
  const text = value === null ? name : value === '' ? (label ?? name) : `${name}: ${value}`;
  return (
    <span className={value === null ? 'parcel-pill' : 'parcel-pill on'}>
      <Menu position="bottom-start" closeOnItemClick={!keepOpen} shadow="md" radius="md">
        <Menu.Target>
          <button type="button" className="parcel-pill-label">
            {text}
            {value === null && <span className="caret" aria-hidden> ▾</span>}
          </button>
        </Menu.Target>
        <Menu.Dropdown miw={200}>{children}</Menu.Dropdown>
      </Menu>
      {value !== null && (
        <button type="button" className="parcel-pill-x" onClick={onClear} aria-label={`Filter ${name} entfernen`}>×</button>
      )}
    </span>
  );
}

/** A range filter: presets plus "von"/"bis" fields. Value "800-2000", "800-" or "-2000". */
function RangePill({ name, unit = '', value, presets, onChange }: {
  name: string;
  unit?: string;
  value: string | null;
  presets: [string, string][];
  onChange: (v: string | null) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [lo, hi] = value?.includes('-') ? value.split('-') : [value ?? '', value ?? ''];
  const [from, setFrom] = useState(lo);
  const [to, setTo] = useState(hi);
  useEffect(() => {
    setFrom(lo);
    setTo(hi);
  }, [lo, hi]);
  const apply = (v: string | null) => {
    onChange(v);
    setOpened(false);
  };
  const shown = rangeLabel(value, unit);
  return (
    <span className={shown ? 'parcel-pill on' : 'parcel-pill'}>
      <Popover opened={opened} onChange={setOpened} position="bottom-start" shadow="md" radius="md" width={240}>
        <Popover.Target>
          <button type="button" className="parcel-pill-label" onClick={() => setOpened((o) => !o)}>
            {shown ? `${name}: ${shown}` : name}
            {!shown && <span className="caret" aria-hidden> ▾</span>}
          </button>
        </Popover.Target>
        <Popover.Dropdown>
          <div className="range-presets">
            {presets.map(([text, v]) => (
              <button key={v} type="button" className={v === value ? 'range-preset on' : 'range-preset'} onClick={() => apply(v)}>
                {text}
              </button>
            ))}
          </div>
          <form onSubmit={(e) => { e.preventDefault(); apply(from || to ? `${from.replace(/\D/g, '')}-${to.replace(/\D/g, '')}` : null); }}>
            <Group gap={8} mt={10} wrap="nowrap">
              <TextInput size="xs" label="von" value={from} onChange={(e) => setFrom(e.currentTarget.value)} inputMode="numeric" />
              <TextInput size="xs" label="bis" value={to} onChange={(e) => setTo(e.currentTarget.value)} inputMode="numeric" />
            </Group>
            <Button type="submit" size="xs" mt={10} fullWidth color="dark">Übernehmen</Button>
          </form>
        </Popover.Dropdown>
      </Popover>
      {shown && <button type="button" className="parcel-pill-x" onClick={() => onChange(null)} aria-label={`Filter ${name} entfernen`}>×</button>}
    </span>
  );
}

function SearchHelp() {
  return (
    <Popover position="bottom-end" width={340} shadow="md" radius="md">
      <Popover.Target>
        <button type="button" className="searchbar-help">Suchsprache</button>
      </Popover.Target>
      <Popover.Dropdown>
        <dl className="syntax">
          <dt><span className="op">Lindenstrasse 12 Oberägeri</span></dt>
          <dd>Adresse, auch nur die Strasse.</dd>
          <dt><span className="op">Brunnen</span> <span className="op">Buchs SG</span></dt>
          <dd>Ort oder Gemeinde: alle Parzellen rund um das Zentrum.</dd>
          <dt><span className="op">Oberägeri 1234</span></dt>
          <dd>Parzelle: Gemeinde und Nummer. Nur die Nummer sucht in der ganzen Schweiz, "877 SZ" in einem Kanton.</dd>
          <dt><span className="op">CH607465170666</span></dt>
          <dd>E-GRID (eidg. Grundstücksnummer).</dd>
          <dt><span className="op">EGID 190123456</span></dt>
          <dd>Gebäude aus dem Gebäuderegister (GWR).</dd>
          <dt><span className="op">2'687'450, 1'220'310</span> <span className="op">47.136, 8.618</span></dt>
          <dd>Koordinate in LV95 oder WGS84.</dd>
        </dl>
      </Popover.Dropdown>
    </Popover>
  );
}
