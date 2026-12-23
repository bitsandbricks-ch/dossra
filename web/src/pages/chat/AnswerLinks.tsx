/**
 * Saved answers of the office as links, without names: on the project page, and on the page of a file or norm those
 * that cite it (docs/ai-answers.md, "Saved answers in search"). A link opens the answer on the search page's tab
 * Antworten.
 */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { formatDate } from '../../format';
import { stateOf } from '../search/SavedAnswers';
import { answersCiting, type OfficeAnswer } from './api';

const SHOWN = 5;

const stateNote = (x: OfficeAnswer) => stateOf(x).text.replace(/^Quellen? /, '').replace(/^./, (c) => c.toLowerCase());

const answerHref = (x: OfficeAnswer) =>
  `/?${new URLSearchParams({ q: x.question, ...(x.project ? { projekt: x.project.id } : {}), tab: 'antworten' })}`;

export function AnswerLinks({ answers, all = false }: {
  answers: OfficeAnswer[];
  /** Every answer at once, not only the first ones. */
  all?: boolean;
}) {
  const [open, setOpen] = useState(all);
  return (
    <>
      {(open ? answers : answers.slice(0, SHOWN)).map((x) => (
        <Link key={x.id} className="talk-row" to={answerHref(x)}>
          <span>
            <b>{x.question}</b>
            <small>{x.answer.sources.length} {x.answer.sources.length === 1 ? 'Quelle' : 'Quellen'} · {stateNote(x)}</small>
          </span>
          <time>{formatDate(x.created)}</time>
        </Link>
      ))}
      {!open && answers.length > SHOWN && (
        <button type="button" className="link-button" onClick={() => setOpen(true)}>Alle {answers.length} Antworten anzeigen</button>
      )}
    </>
  );
}

/** The saved answers that cite this file or norm. Empty while loading and when it fails: the page works without them. */
export function useAnswersCiting(kind: 'datei' | 'norm', id: string): OfficeAnswer[] {
  const [found, setFound] = useState<{ id: string; answers: OfficeAnswer[] }>({ id: '', answers: [] });
  useEffect(() => {
    const ctrl = new AbortController();
    answersCiting(kind, id, ctrl.signal).then((answers) => setFound({ id, answers }), () => undefined);
    return () => ctrl.abort();
  }, [kind, id]);
  return found.id === id ? found.answers : [];
}
