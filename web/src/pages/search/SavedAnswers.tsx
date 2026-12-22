/**
 * Saved answers of the office that fit the search (mock chat-modus/5-suche.png): "Schon beantwortet" above the results,
 * and all of them on the tab Antworten. Never says who asked (docs/ai-answers.md, "Saved answers in search").
 */
import { IconMessage2 } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { formatDate } from '../../format';
import { findAnswers, type OfficeAnswer } from '../chat/api';
import { AnswerText, SourcePills } from './AnswerCard';

const plain = (question: string) => question.toLowerCase().replace(/[?!.\s]+$/, '').replace(/\s+/g, ' ').trim();

/** The saved answers for a search; `ready` once it is known whether there are any. `null` asks for none. */
export function useSavedAnswers(q: string | null, projekt: string[]) {
  const key = q === null ? null : JSON.stringify([q, projekt]);
  const [found, setFound] = useState<{ key: string | null; items: OfficeAnswer[] }>({ key: null, items: [] });
  useEffect(() => {
    if (key === null) return;
    const ctrl = new AbortController();
    const [text, projects] = JSON.parse(key) as [string, string[]];
    findAnswers(text, projects, ctrl.signal).then(
      (items) => setFound({ key, items }),
      () => !ctrl.signal.aborted && setFound({ key, items: [] }), // the search works without them
    );
    return () => ctrl.abort();
  }, [key]);
  const ready = found.key === key;
  const items = ready && key !== null ? found.items : [];
  return {
    ready,
    items,
    /** Exactly this question has an answer whose sources are unchanged: no need to ask the AI by itself. */
    answered: items.some((x) => plain(x.question) === plain(q ?? '') && !isChanged(x)),
  };
}

export const isChanged = (x: OfficeAnswer) => x.answer.sources.some((s) => s.changed);

export function SavedAnswer({ item, full, open, onOpen, onMore, more = 0, onGoOn, onAgain }: {
  item: OfficeAnswer;
  /** The whole answer (tab Antworten), not only the short one. */
  full: boolean;
  open: number | null;
  onOpen: (n: number) => void;
  /** To the tab Antworten. */
  onMore?: () => void;
  /** How many further answers there. */
  more?: number;
  onGoOn: () => void;
  onAgain?: () => void;
}) {
  const { answer, question, project, created } = item;
  const short = full || answer.summary.length === 0 ? answer : { ...answer, sections: [], not_found: [] };
  const cited = new Set([...short.summary, ...short.sections.flatMap((x) => x.items)].flatMap((x) => x.sources));
  const changed = isChanged(item);
  return (
    <section className="card answer" aria-label={`Schon beantwortet: ${question}`}>
      <div className="answer-main">
        <div className="answer-head">
          <IconMessage2 size={19} stroke={1.6} aria-hidden />
          <h2>Schon beantwortet</h2>
          <span className={changed ? 'saved-state changed' : 'saved-state'}>{changed ? 'Quelle seither geändert' : 'Quellen unverändert'}</span>
          <span style={{ flex: 1 }} />
          <span className="saved-when">{[formatDate(created), project && `${project.number} ${project.name}`].filter(Boolean).join(' · ')}</span>
        </div>
        <b className="saved-question">{question}</b>
        <div className="answer-text"><AnswerText answer={short} open={open} onOpen={onOpen} /></div>
        <div className="talk-sources"><SourcePills sources={answer.sources.filter((x) => cited.has(x.n))} open={open} onOpen={onOpen} /></div>
      </div>
      <div className="answer-actions">
        {!full && short !== answer && answer.sections.length > 0 && <button type="button" className="link-button" onClick={onMore}>Ganze Antwort</button>}
        <button type="button" className="link-button" onClick={onGoOn}>Im Chat weiterfragen</button>
        {onAgain && <button type="button" className="link-button" onClick={onAgain}>Neu beantworten</button>}
        <span style={{ flex: 1 }} />
        {more > 0 && <button type="button" className="link-button" onClick={onMore}>{more === 1 ? '1 weitere Antwort' : `${more} weitere Antworten`}</button>}
      </div>
    </section>
  );
}
