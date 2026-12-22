/**
 * The tabs above the results, as in Google: Alle, KI-Antwort, Dateien, Normen, Projekte … (board "Idee 23c").
 * A tab for a kind of result is the `art` value in the address (filters.ts, ART_KINDS), the AI tab is `tab=ki`. Only
 * kinds with results have a tab. A new kind in ART_KINDS gets its tab by itself, and so does a public data part with its own
 * entries (DataGroups.tsx), such as Ausschreibungen.
 */
import type { DataGroup } from '../../api';
import { formatNumber } from '../../format';
import { useFeatures } from '../../features';
import { ART_KINDS, type Filters } from './filters';

export function ResultTabs({ filters, counts, data, ai, onAi, saved, onSaved, onChange }: {
  filters: Filters;
  counts: Record<string, number>;
  /** Public data that fits the search. */
  data: DataGroup[];
  /** There is an AI tab. */
  ai: boolean;
  /** The AI tab is open. */
  onAi: boolean;
  /** Saved answers that fit (SavedAnswers.tsx), and whether their tab is open. */
  saved: number;
  onSaved: boolean;
  /** Address values to change; null removes one. */
  onChange: (changes: Record<string, string | null>) => void;
}) {
  const { areas, labels } = useFeatures();
  // Older addresses: normen=nur, and several kinds at once (art=dateien,normen) mark each of them.
  const chosen = filters.art ?? (filters.normen === 'nur' ? ['normen'] : []);
  const kinds = ART_KINDS.filter((k) => (k.key !== 'normen' || areas.norms) && (k.key !== 'projekte' || (areas.projects && filters.projekt.length === 0))
    && (chosen.includes(k.key) || counts[k.key] > 0));
  const onOther = onAi || onSaved;
  const tab = (key: string, label: string, on: boolean, changes: Record<string, string | null>, count?: number) => (
    <button key={key} type="button" className={on ? 'on' : undefined} aria-current={on ? 'page' : undefined}
      onClick={() => onChange({ tab: null, art: null, normen: null, doc: null, seite: null, ...changes })}>
      {label}{count !== undefined && <span className="tab-count">{formatNumber(count)}</span>}
    </button>
  );
  return (
    <nav className="result-tabs" aria-label="Ergebnisse">
      {tab('alle', 'Alle', !onOther && chosen.length === 0, {})}
      {(ai || onAi) && tab('ki', 'KI-Antwort', onAi, { tab: 'ki' })}
      {(saved > 0 || onSaved) && tab('antworten', 'Antworten', onSaved, { tab: 'antworten' }, saved)}
      {kinds.map((k) => tab(k.key, k.key === 'projekte' ? labels.projects : k.label, !onOther && chosen.includes(k.key),
        // A Dateityp fits files only: norms, projects and images would come up empty.
        { art: k.key, ...(k.key === 'dateien' ? {} : { typ: null }) }, counts[k.key]))}
      {data.filter((g) => g.mode === 'feed' && (g.total > 0 || chosen.includes(g.key)))
        .map((g) => tab(g.key, g.name, !onOther && chosen.includes(g.key), { art: g.key, typ: null }, g.total))}
    </nav>
  );
}
