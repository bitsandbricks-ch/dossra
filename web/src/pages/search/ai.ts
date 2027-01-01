/** KI-Antworten in search (/api/ai/answer, docs/ai-answers.md): the call, its answer, and when it is asked. */
import { useEffect, useReducer, useState } from 'react';
import { ApiError, post } from '../../api';
import { useOptionalUser } from '../../auth';
import { formatNumber } from '../../format';

/** A document the answer cites. `text` is the piece the AI got; `marks` are the places of its quotes in it. */
export interface AnswerSource {
  n: number;
  kind: 'file' | 'norm';
  id: string;
  /** Its page in the index, to find it again for a follow-up question. */
  ref: number;
  title: string;
  /** Norms: the name next to the number. */
  subject?: string | null;
  /** "TEST 901:2026 · S. 5" or "Brandschutzkonzept, 15.03.2025 · S. 1". */
  label: string;
  /** "S. 5", or empty for files without pages. */
  page: string;
  ext: string;
  edition: string | null;
  status: string | null;
  date: string | null;
  project: string | null;
  /** The file to open, on `page_no`; a norm without the office's own file has `link` instead. */
  document_id: string | null;
  page_no: number | null;
  path: string | null;
  source_id: string | null;
  link: string | null;
  text: string;
  /** [start, end) in characters (code points, as Python counts them). */
  marks: [number, number][];
  /** In a saved answer: a quoted place is no longer in the file. */
  changed?: boolean;
}

export interface UnreadNorm {
  id: string;
  code: string;
  title: string;
  edition: string | null;
  publisher: string | null;
  viewer_url: string | null;
  /** The office has the text, but the AI may not read it. */
  has_text: boolean;
}

/** A sentence, list entry or table row, with the numbers of its sources. */
export interface AnswerItem {
  text: string;
  /** Table rows: one per column. */
  cells: string[];
  sources: number[];
}

export interface AnswerSection {
  title: string;
  kind: 'text' | 'list' | 'table';
  columns: string[];
  items: AnswerItem[];
}

export interface Answer {
  question: string;
  words: string[];
  found: boolean;
  /** The short answer, one or two sentences. */
  summary: AnswerItem[];
  sections: AnswerSection[];
  not_found: string[];
  /** Questions to go on with. */
  suggestions: string[];
  sources: AnswerSource[];
  unread: UnreadNorm[];
  /** Sentences, entries and rows left out because their quote or number was not in the source. */
  dropped: number;
  provider: string;
  /** Where the provider's data centre is: "Schweiz". */
  place: string;
  sent: { label: string; text: string }[];
  /** How many earlier questions and answers went along. */
  sent_talk: number;
  /** There were more matching pages than the AI got. */
  more: boolean;
  /** When the saved answers were given that led to its pages. */
  earlier?: string[];
  /** Written by a person in the office, in place of the AI's answer. */
  corrected?: boolean;
  /** The chat it was saved in (pages/chat); null when it was not saved. */
  chat_id?: string | null;
  answer_id?: string | null;
}

/** A follow-up question under the answer; without `answer` and `error` the AI is still writing. */
export interface Turn {
  question: string;
  answer: Answer | null;
  error: string | null;
}

export interface AskInput {
  q: string;
  projekt: string[];
  typ: string[];
  quelle: string[];
  tag?: string[];
  jahr: string | null;
  ordner: string | null;
  unterordner: boolean;
  normen: 'aus' | 'nur' | null;
}

/** `chat`: ask in this saved chat, with its talk so far. `statt`: put the answer in place of this one. */
export const askAi = (body: AskInput & { chat?: string | null; statt?: string }) => post<Answer>('/api/ai/answer', body);

export const failed = (e: unknown) => (e instanceof ApiError ? e.message : 'Der Server ist nicht erreichbar.');

/** The answer as plain text with its sources, to copy. */
export function plainAnswer(x: Answer): string {
  const cited = (i: AnswerItem) => `${i.text}${i.sources.length ? ` [${i.sources.join(', ')}]` : ''}`;
  const lines = x.summary.map(cited);
  for (const s of x.sections) {
    lines.push('', [s.title, s.columns.join(' | ')].filter(Boolean).join(': '), ...s.items.map((i) => `- ${cited(i)}`));
  }
  if (x.not_found.length) lines.push('', `Nicht gefunden: ${x.not_found.join(' ')}`);
  lines.push('', 'Quellen:', ...x.sources.map((i) => `[${i.n}] ${i.label}`));
  return lines.join('\n').replaceAll('**', '');
}

/** Answers of this browser tab, so opening a source and coming back keeps the talk. The server keeps the answers as a chat. */
const memory = new Map<string, { at: number; answer: Answer; turns: Turn[] }>();
const KEEP_MS = 30 * 60 * 1000;
const listeners = new Set<() => void>();
const changed = () => listeners.forEach((f) => f());
export const forgetAnswers = () => memory.clear();

/**
 * The answer for one search, and the follow-up questions under it. It is asked by itself (`auto`) for a finished
 * question, one that ends with "?": the search follows every key, and half a question must not be sent. Everything
 * else waits for `ask()`. Coming back to a question answered in the last half hour does not ask again.
 */
export function useAnswer(input: AskInput, auto: boolean) {
  const user = useOptionalUser();
  const search = JSON.stringify(input);
  const key = `${user?.id ?? ''} ${search}`;
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const [asked, setAsked] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ key: string; text: string } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const byHand = asked === key;
  const wanted = auto || byHand;

  useEffect(() => {
    listeners.add(redraw);
    return () => {
      listeners.delete(redraw);
    };
  }, []);

  useEffect(() => {
    const known = memory.get(key);
    if (known && Date.now() - known.at > KEEP_MS) {
      memory.delete(key);
      changed();
    } else if (known) return;
    if (!wanted) return;
    let live = true;
    setProblem(null);
    askAi(JSON.parse(search) as AskInput).then(
      (answer) => {
        if (!live) return;
        memory.set(key, { at: Date.now(), answer, turns: [] });
        changed();
      },
      (e) => live && setProblem({ key, text: failed(e) }),
    );
    return () => {
      live = false;
    };
  }, [key, search, wanted, attempt]);

  const entry = memory.get(key);
  const turns = entry?.turns ?? [];

  /** Ask a follow-up question, or the one at `at` again. */
  function askMore(question: string, at = turns.length) {
    const talk = memory.get(key);
    if (!talk || talk.turns.some((t, i) => i !== at && !t.answer && !t.error)) return;
    const put = (turn: Turn) => {
      const now = memory.get(key);
      if (!now) return;
      memory.set(key, { ...now, at: Date.now(), turns: [...now.turns.slice(0, at), turn, ...now.turns.slice(at + 1)] });
      changed();
    };
    put({ question, answer: null, error: null });
    askAi({ ...(JSON.parse(search) as AskInput), q: question, chat: talk.answer.chat_id }).then(
      (answer) => put({ question, answer, error: null }),
      (e) => put({ question, answer: null, error: failed(e) }),
    );
  }

  const error = !entry && wanted && problem?.key === key ? problem.text : null;
  return {
    /** Null also when nothing was found: then the page shows no answer at all. */
    answer: entry?.answer.found ? entry.answer : null,
    turns,
    error,
    loading: wanted && !entry && !error,
    /** Asked with the button, and nothing was found. */
    nothing: byHand && entry?.answer.found === false,
    /** Nothing was found, however it was asked. */
    empty: entry?.answer.found === false,
    canAsk: !wanted && !entry?.answer.found,
    ask: () => setAsked(key),
    askMore,
    retry: () => setAttempt((n) => n + 1),
  };
}

/** Text cut at the marks: every second part is a quote. Overlapping marks become one. */
export function markedParts(text: string, marks: [number, number][]): { text: string; hit: boolean }[] {
  const chars = Array.from(text); // code points, as the server counts
  const out: { text: string; hit: boolean }[] = [];
  let at = 0;
  for (const [start, end] of [...marks].sort((a, b) => a[0] - b[0])) {
    const from = Math.max(start, at);
    if (end <= from) continue;
    if (from > at) out.push({ text: chars.slice(at, from).join(''), hit: false });
    out.push({ text: chars.slice(from, end).join(''), hit: true });
    at = end;
  }
  if (at < chars.length) out.push({ text: chars.slice(at).join(''), hit: false });
  return out;
}

/** "Ausgabe 2026, gültig" for a norm, "Stand 15.03.2025" for a file. */
export function standOf(x: AnswerSource): string {
  if (x.kind === 'norm') return [x.edition ? `Ausgabe ${x.edition}` : 'Ausgabe unbekannt', x.status].filter(Boolean).join(', ');
  return x.date ? `Stand ${x.date}` : '';
}

export const passages = (n: number) => `${formatNumber(n)} ${n === 1 ? 'Textstelle' : 'Textstellen'}`;

/** "TEST 901 Demonorm Holzbau" for a norm, the title for a file. */
export const fullTitle = (x: AnswerSource) => (x.subject && !x.subject.startsWith(x.title) ? `${x.title} ${x.subject}` : x.subject || x.title);
