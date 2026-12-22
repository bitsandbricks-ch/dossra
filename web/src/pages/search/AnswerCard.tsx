/**
 * "Antwort aus euren Dateien und Grundlagen" (boards "Idee 23" and "Idee 23c"). AnswerPreview is the short form above
 * the results. AnswerCard is the tab KI-Antwort: a short answer, then lists and tables, all with numbered sources; the
 * list of sources, norms the AI did not read, a field to go on asking, and what was sent. A click on a source shows its
 * place on the right (SourcePanel.tsx). The page shows neither when nothing was found.
 */
import { Modal } from '@mantine/core';
import { IconArrowUp, IconMessage2 } from '@tabler/icons-react';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { formatDate } from '../../format';
import { fullTitle, passages, standOf, type Answer, type AnswerSection, type AnswerSource, type Turn } from './ai';

const SOURCES_SHOWN = 3;
const PREVIEW_ITEMS = 3;

/** The source shown on the right: number `n` of the first answer (turn 0) or of a follow-up answer (turn 1, 2, …). */
export interface OpenSource {
  /** A saved answer (SavedAnswers.tsx) instead of the one on the page. */
  saved?: string;
  turn: number;
  n: number;
}

/** The model may set a value in **bold**; everything else stays plain text. */
function withBold(text: string): ReactNode[] {
  return text.split(/\*\*(.+?)\*\*/).map((t, i) => (i % 2 ? <b key={i}>{t}</b> : t));
}

function Section({ section, cite }: { section: AnswerSection; cite: (sources: number[]) => ReactNode }) {
  return (
    <div className="answer-section">
      {section.title && <h3>{section.title}</h3>}
      {section.kind === 'text' && <p>{section.items.map((x, i) => <span key={i}>{withBold(x.text)}{cite(x.sources)} </span>)}</p>}
      {section.kind === 'list' && <ul>{section.items.map((x, i) => <li key={i}>{withBold(x.text)}{cite(x.sources)}</li>)}</ul>}
      {section.kind === 'table' && (
        <div className="answer-table">
          <table>
            <thead><tr>{section.columns.map((c, i) => <th key={i} scope="col">{c}</th>)}<th scope="col">Quelle</th></tr></thead>
            <tbody>
              {section.items.map((x, i) => (
                <tr key={i}>{x.cells.map((c, j) => <td key={j}>{withBold(c)}</td>)}<td>{cite(x.sources)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** The short answer, the sections and what is missing. */
export function AnswerText({ answer, open, onOpen }: { answer: Answer; open: number | null; onOpen: (n: number) => void }) {
  const cite = (sources: number[]) => sources.map((n) => (
    <button key={n} type="button" className={n === open ? 'cite current' : 'cite'} title={answer.sources[n - 1].label}
      aria-label={`Quelle ${n}: ${answer.sources[n - 1].label}`} onClick={() => onOpen(n)}>
      {n}
    </button>
  ));
  const earlier = answer.earlier ?? [];
  return (
    <>
      {earlier.length > 0 && (
        <span className="answer-earlier">
          Ausgehend von {earlier.length === 1 ? `1 früheren Antwort vom ${formatDate(earlier[0])}` : `${earlier.length} früheren Antworten`}. Quellen neu geprüft.
        </span>
      )}
      {answer.summary.length > 0 && (
        <p className="answer-lead">{answer.summary.map((x, i) => <span key={i}>{withBold(x.text)}{cite(x.sources)} </span>)}</p>
      )}
      {answer.sections.map((x, i) => <Section key={i} section={x} cite={cite} />)}
      {answer.not_found.length > 0 && <div className="warn-note"><b>Nicht gefunden:</b> {answer.not_found.join(' ')}</div>}
    </>
  );
}

function Sources({ sources, open, onOpen }: { sources: AnswerSource[]; open: number | null; onOpen: (n: number) => void }) {
  const [all, setAll] = useState(false);
  const shown = all ? sources : sources.slice(0, SOURCES_SHOWN);
  return (
    <div className="answer-sources">
      <div className="answer-sources-head">
        <b>{sources.length} {sources.length === 1 ? 'Quelle' : 'Quellen'}</b> Klick öffnet die Stelle rechts
      </div>
      {shown.map((x) => (
        <button key={x.n} type="button" className={x.n === open ? 'answer-row current' : 'answer-row'}
          aria-pressed={x.n === open} onClick={() => onOpen(x.n)}>
          <span className="answer-row-n">{x.n}</span>
          <span><span className="ext">{x.ext || (x.kind === 'norm' ? 'Norm' : 'Datei')}</span></span>
          <span className="answer-row-title"><b>{fullTitle(x)}</b>{x.project && <span> · {x.project}</span>}</span>
          <span className="answer-row-stand">{standOf(x)}</span>
          <span className="mono">{x.page}</span>
        </button>
      ))}
      {sources.length > SOURCES_SHOWN && (
        <button type="button" className="answer-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? 'Weniger Quellen' : `Alle ${sources.length} Quellen anzeigen`}
        </button>
      )}
    </div>
  );
}

/** Sources as small buttons with document, page and edition. */
export function SourcePills({ sources, open, onOpen }: { sources: AnswerSource[]; open: number | null; onOpen: (n: number) => void }) {
  return sources.map((x) => (
    <button key={x.n} type="button" className={x.n === open ? 'talk-source current' : 'talk-source'} onClick={() => onOpen(x.n)}>
      <b>{x.n}</b> {x.label}
    </button>
  ));
}

function Head({ onHide, chat }: { onHide?: () => void; chat?: string | null }) {
  return (
    <div className="answer-head">
      <IconMessage2 size={19} stroke={1.6} aria-hidden />
      <h2>Antwort aus euren Dateien und Grundlagen</h2>
      <span className="tag">KI</span>
      <span style={{ flex: 1 }} />
      {chat && <Link className="link-button" to={`/chat/${chat}`}>Im Chat öffnen</Link>}
      {onHide && <button type="button" className="link-button" onClick={onHide}>Ausblenden</button>}
    </div>
  );
}

/** The short form above the results: the short answer, the start of the first section, and the way to the rest. */
export function AnswerPreview({ answer, talk, open, onOpen, onHide, onMore }: {
  answer: Answer;
  /** How many follow-up questions there are. */
  talk: number;
  open: OpenSource | null;
  onOpen: (source: OpenSource) => void;
  onHide: () => void;
  onMore: () => void;
}) {
  const short = { ...answer, sections: answer.sections.slice(0, 1).map((x) => ({ ...x, items: x.items.slice(0, PREVIEW_ITEMS) })) };
  const cited = new Set([...short.summary, ...short.sections.flatMap((x) => x.items)].flatMap((x) => x.sources));
  const openHere = (n: number) => onOpen({ turn: 0, n });
  const at = open?.turn === 0 ? open.n : null;
  return (
    <section className="card answer" aria-label="Antwort der KI">
      <div className="answer-main">
        <Head onHide={onHide} />
        <div className="answer-text"><AnswerText answer={short} open={at} onOpen={openHere} /></div>
        <div className="talk-sources"><SourcePills sources={answer.sources.filter((x) => cited.has(x.n))} open={at} onOpen={openHere} /></div>
        <button type="button" className="outline-button answer-open" onClick={onMore}>
          {talk > 0 ? 'Zum Gespräch' : 'Ganze Antwort und weiter fragen'}
        </button>
      </div>
      <div className="answer-foot"><b>Recherchehilfe, keine Prüfung, ob etwas einer Norm entspricht. Massgebend ist das Original.</b></div>
    </section>
  );
}

/** One follow-up question with its answer. */
function FollowUp({ turn, open, onOpen, onRetry }: { turn: Turn; open: number | null; onOpen: (n: number) => void; onRetry: () => void }) {
  const { question, answer, error } = turn;
  return (
    <div className="talk-turn">
      <div className="talk-question">{question}</div>
      <div className="answer-text">
        {!answer && !error && <p className="answer-wait"><span className="spinner" />Liest die passenden Stellen …</p>}
        {error && (
          <p><b>Keine Antwort.</b> {error} <button type="button" className="link-button" onClick={onRetry}>Nochmals versuchen</button></p>
        )}
        {answer && !answer.found && <p>Dazu steht nichts in den Dateien und Grundlagen, die du öffnen darfst.</p>}
        {answer?.found && <AnswerText answer={answer} open={open} onOpen={onOpen} />}
      </div>
      {answer?.found && (
        <div className="talk-sources">
          <SourcePills sources={answer.sources} open={open} onOpen={onOpen} />
        </div>
      )}
    </div>
  );
}

export function AnswerCard({ answer, turns, open, onOpen, onAsk }: {
  answer: Answer;
  turns: Turn[];
  open: OpenSource | null;
  onOpen: (source: OpenSource) => void;
  /** A follow-up question; with `at` the turn to ask again. */
  onAsk: (question: string, at?: number) => void;
}) {
  const [showSent, setShowSent] = useState(false);
  const [text, setText] = useState('');
  const end = useRef<HTMLFormElement>(null);
  const waiting = turns.some((t) => !t.answer && !t.error);
  // Keep the field in view when a question was asked or answered here, not when the page opens with an older talk.
  const askedHere = useRef(false);
  useEffect(() => {
    if (askedHere.current) end.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
  }, [turns.length, waiting]);

  const ask = (question: string, at?: number) => {
    askedHere.current = true;
    onAsk(question, at);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (waiting || text.trim().length < 2) return;
    ask(text.trim());
    setText('');
  };
  const openOf = (turn: number) => (open?.turn === turn ? open.n : null);
  const answers = [answer, ...turns.flatMap((t) => (t.answer ? [t.answer] : []))];
  const suggestions = answers[answers.length - 1].suggestions;
  const sent = answers.reduce((n, x) => n + x.sent.length, 0);
  const dropped = answers.reduce((n, x) => n + x.dropped, 0);

  return (
    <section className="card answer" aria-label="Antwort der KI">
      <div className="answer-main">
        <Head chat={answer.chat_id} />
        <div className="answer-text"><AnswerText answer={answer} open={openOf(0)} onOpen={(n) => onOpen({ turn: 0, n })} /></div>
      </div>
      <Sources sources={answer.sources} open={openOf(0)} onOpen={(n) => onOpen({ turn: 0, n })} />
      {answer.unread.map((n) => (
        <div key={n.id} className="answer-unread">
          <span>
            <b>{n.code} {n.title.replace(n.code, '').trim()}{n.edition ? `, Ausgabe ${n.edition}` : ''}:</b>{' '}
            {n.has_text ? 'Die KI darf diesen Text nicht lesen.' : 'nur im Register. Die KI hat den Text nicht gelesen.'}
          </span>
          {n.viewer_url && (
            <a href={n.viewer_url} target="_blank" rel="noreferrer">
              {n.publisher === 'SIA' ? 'Im SIA-Viewer öffnen' : 'Beim Herausgeber öffnen'}
            </a>
          )}
        </div>
      ))}
      <div className="talk">
        <div className="talk-turns" aria-live="polite">
          {turns.map((t, i) => (
            <FollowUp key={i} turn={t} open={openOf(i + 1)} onOpen={(n) => onOpen({ turn: i + 1, n })} onRetry={() => ask(t.question, i)} />
          ))}
        </div>
        {!waiting && suggestions.length > 0 && (
          <div className="talk-suggestions">
            {suggestions.map((x) => <button key={x} type="button" className="chip" onClick={() => ask(x)}>{x}</button>)}
          </div>
        )}
        <form className="talk-form" ref={end} onSubmit={submit}>
          <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="Weiter fragen …"
            aria-label="Weitere Frage zu dieser Antwort" />
          <button type="submit" aria-label="Frage senden" disabled={waiting || text.trim().length < 2}><IconArrowUp size={18} aria-hidden /></button>
        </form>
      </div>
      <div className="answer-foot">
        <b>Recherchehilfe, keine Prüfung, ob etwas einer Norm entspricht. Massgebend ist das Original.</b>
        <span>
          Nur aus Dateien, die du auf dem NAS öffnen darfst. KI: {answer.provider}, {answer.place}. Gesendet:{' '}
          {answers.length > 1 ? 'das Gespräch' : 'deine Frage'} und {passages(sent)}.{' '}
          <button type="button" className="link-button" onClick={() => setShowSent(true)}>Ansehen</button>
        </span>
        {answers.some((x) => x.more) && <span>Die KI hat nur die passendsten Stellen gelesen. Weitere Treffer stehen unter «Alle».</span>}
        {dropped > 0 && <span>{dropped === 1 ? 'Eine Aussage' : `${dropped} Aussagen`} ohne gültigen Beleg weggelassen.</span>}
      </div>
      <Modal opened={showSent} onClose={() => setShowSent(false)} title="An die KI gesendet" size="xl" radius="lg" centered>
        <div className="answer-sent">
          {answers.map((a, k) => (
            <div key={k} className="answer-sent">
              <div>
                <div className="label">Frage</div>{a.question}
                {a.sent_talk > 0 && <div className="mono">mit den Fragen und Antworten davor (höchstens 5)</div>}
              </div>
              {a.sent.map((x, i) => (
                <div key={i}>
                  <div className="label">Textstelle {i + 1}</div>
                  <div className="mono">{x.label}</div>
                  <div className="page-text">{x.text}</div>
                </div>
              ))}
            </div>
          ))}
        </div>
      </Modal>
    </section>
  );
}
