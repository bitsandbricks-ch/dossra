/** Swiss formats for dates, numbers and sizes (brand guide: 21.12.2026, 1'250 m², SIA 181:2020). */

/** 31204 -> "31'204". */
export function formatNumber(n: number): string {
  const sign = n < 0 ? '-' : '';
  const [int, dec] = Math.abs(n).toString().split('.');
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, "'");
  return sign + grouped + (dec ? ',' + dec : '');
}

/** ISO date or date-time -> "21.12.2026". Empty text for missing or broken values. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const dd = String(d.getDate()).padStart(2, '0');
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  return `${dd}.${mm}.${d.getFullYear()}`;
}

/** 1536 -> "1,5 KB". */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let v = bytes / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v < 10 ? v.toFixed(1).replace('.', ',') : Math.round(v)} ${units[i]}`;
}

const WEEKDAYS = ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa'];

/** Start page times: "vor 20 Min.", "heute 09:12", "gestern", "Fr 18.12." within a week, else "18.12.2026". */
export function formatWhen(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const min = Math.floor((now.getTime() - d.getTime()) / 60000);
  if (min < 1) return 'gerade eben';
  if (min < 60) return `vor ${min} Min.`;
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((day(now) - day(d)) / 86400000);
  const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  if (days === 0) return `heute ${hm}`;
  if (days === 1) return 'gestern';
  if (days < 7) return `${WEEKDAYS[d.getDay()]} ${String(d.getDate()).padStart(2, '0')}.${String(d.getMonth() + 1).padStart(2, '0')}.`;
  return formatDate(iso);
}

/** "vor 4 Min.", "vor 3 Std.", "vor 2 Tagen", or the date when older than a week. */
export function formatAgo(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const min = Math.round((now.getTime() - d.getTime()) / 60000);
  if (min < 1) return 'gerade eben';
  if (min < 60) return `vor ${min} Min.`;
  const h = Math.round(min / 60);
  if (h < 24) return `vor ${h} Std.`;
  const days = Math.round(h / 24);
  if (days <= 7) return days === 1 ? 'vor 1 Tag' : `vor ${days} Tagen`;
  return formatDate(iso);
}

export interface SnippetPart {
  text: string;
  hit: boolean;
}

const ENTITIES: Record<string, string> = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#x27;': "'", '&#39;': "'" };

function unescapeHtml(s: string): string {
  return s.replace(/&(amp|lt|gt|quot|#x27|#39);/g, (m) => ENTITIES[m] ?? m);
}

/**
 * The server's snippet is escaped text with the matches in <b>…</b>. We split it into plain parts
 * and match parts and render them as React text, so no HTML from a file ever reaches the page.
 */
export function snippetParts(snippet: string | null | undefined): SnippetPart[] {
  if (!snippet) return [];
  const parts: SnippetPart[] = [];
  const re = /<b>(.*?)<\/b>/gs;
  let last = 0;
  for (let m = re.exec(snippet); m; m = re.exec(snippet)) {
    if (m.index > last) parts.push({ text: unescapeHtml(snippet.slice(last, m.index)), hit: false });
    parts.push({ text: unescapeHtml(m[1]), hit: true });
    last = m.index + m[0].length;
  }
  if (last < snippet.length) parts.push({ text: unescapeHtml(snippet.slice(last)), hit: false });
  return parts.filter((p) => p.text !== '');
}

/** The search language's operators, shown in mono and Planblau in the headline. */
const OPERATORS = new Set(['AND', 'OR', 'NOT', 'UND', 'ODER', 'NICHT']);

export interface QueryToken {
  text: string;
  op: boolean;
}

/** "holz UND brandschutz" -> [{holz}, {UND, op}, {brandschutz}], keeping the spaces. */
export function queryTokens(q: string): QueryToken[] {
  return q.split(/(\s+)/).filter(Boolean).map((t) => ({ text: t, op: OPERATORS.has(t) || /^[a-z]+:/.test(t) }));
}

/** The plain words of a query, for marking them in page text: no operators, fields, quotes or wildcards. */
export function queryWords(q: string): string[] {
  const words = q
    .replace(/[a-z]+:\S+/g, ' ')
    .replace(/["()~*^]/g, ' ')
    .split(/\s+/)
    .map((w) => w.replace(/^-/, ''))
    .filter((w) => w.length >= 2 && !OPERATORS.has(w));
  return Array.from(new Set(words.map((w) => w.toLowerCase())));
}

/** Splits text into parts, marking each word that starts with one of `words` (so "holz" marks "Holzbau"). */
export function markWords(text: string, words: string[]): SnippetPart[] {
  if (!text) return [];
  if (words.length === 0) return [{ text, hit: false }];
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const re = new RegExp(`((?:${escaped.join('|')})[\\p{L}\\p{N}]*)`, 'giu');
  // split() with a capturing group puts the matches at the odd positions.
  return text.split(re).map((t, i) => ({ text: t, hit: i % 2 === 1 })).filter((p) => p.text !== '');
}

/** Shortens the text before the first match to about `lead` characters, so the match shows in a two-line snippet. */
export function trimToHit(parts: SnippetPart[], lead = 30): SnippetPart[] {
  const first = parts.findIndex((p) => p.hit);
  if (first <= 0) return parts;
  const before = parts.slice(0, first).map((p) => p.text).join('');
  if (before.length <= lead) return parts;
  const cut = before.slice(before.length - lead);
  const start = cut.indexOf(' ') >= 0 ? cut.slice(cut.indexOf(' ') + 1) : cut;
  return [{ text: '… ' + start, hit: false }, ...parts.slice(first)];
}
