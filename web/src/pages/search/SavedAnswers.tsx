/**
 * Saved answers of the office that fit the search (mock chat-modus/5-suche.png): "Schon beantwortet" above the results,
 * and all of them on the tab Antworten. Never says who asked (docs/ai-answers.md, "Saved answers in search").
 */
import { IconMessage2 } from '@tabler/icons-react';
import { useCallback, useEffect, useState } from 'react';
import { formatDate } from '../../format';
import { answerHistory, findAnswers, restoreAnswer, type AnswerVersion, type OfficeAnswer } from '../chat/api';
import { failed } from './ai';
import { AnswerText, SourcePills } from './AnswerCard';
import { CorrectDialog } from './CorrectDialog';

const plain = (question: string) => question.toLowerCase().replace(/[?!.\s]+$/, '').replace(/\s+/g, ' ').trim();

/** The saved answers for a search; `ready` once it is known whether there are any. `null` asks for none. */
export function useSavedAnswers(q: string | null, projekt: string[]) {
  const key = q === null ? null : JSON.stringify([q, projekt]);
  const [found, setFound] = useState<{ key: string | null; items: OfficeAnswer[] }>({ key: null, items: [] });
  const [round, setRound] = useState(0);
  const reload = useCallback(() => setRound((n) => n + 1), []);
  useEffect(() => {
    if (key === null) return;
    const ctrl = new AbortController();
    const [text, projects] = JSON.parse(key) as [string, string[]];
    findAnswers(text, projects, ctrl.signal).then(
      (items) => setFound({ key, items }),
      () => !ctrl.signal.aborted && setFound({ key, items: [] }), // the search works without them
    );
    return () => ctrl.abort();
  }, [key, round]);
  const ready = found.key === key;
  const items = ready && key !== null ? found.items : [];
  return {
    ready,
    items,
    reload,
    /** Exactly this question has an answer whose sources are unchanged and not in doubt: no need to ask the AI by itself. */
    answered: items.some((x) => plain(x.question) === plain(q ?? '') && !isChanged(x) && !x.doubted),
  };
}

export const isChanged = (x: OfficeAnswer) => x.answer.sources.some((s) => s.changed);

/** What to know before trusting it: changed, in doubt, corrected, or nothing special. */
export function stateOf(x: OfficeAnswer): { text: string; warn: boolean } {
  if (isChanged(x)) return { text: 'Quelle seither geändert', warn: true };
  if (x.doubted) return { text: 'Als fraglich gemeldet', warn: true };
  return { text: x.answer.corrected ? `Korrigiert am ${formatDate(x.created)}` : 'Quellen unverändert', warn: false };
}

/** The versions of an answer (mock chat-modus/7-verlauf.png). */
function History({ item, onRestored }: { item: OfficeAnswer; onRestored: () => void }) {
  const [versions, setVersions] = useState<AnswerVersion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    answerHistory(item.id).then(setVersions, (e) => setError(failed(e)));
  }, [item]);
  return (
    <div className="saved-history" role="region" aria-label="Verlauf">
      {error && <div className="notice error" role="alert">{error}</div>}
      {versions?.map((v) => (
        <div key={v.id ?? 'now'} className="saved-version">
          <time>{formatDate(v.created)}</time>
          <span>{v.corrected ? 'Korrigiert' : 'KI-Antwort'}: {v.text.replaceAll('**', '') || 'Liste oder Tabelle'}<small>{v.sources.join(', ')}</small></span>
          {v.id === null ? <span className="saved-now">Gilt jetzt</span> : (
            <button type="button" className="link-button" onClick={() => restoreAnswer(item.id, v.id!).then(onRestored, (e) => setError(failed(e)))}>Wiederherstellen</button>
          )}
        </div>
      ))}
      {versions?.length === 1 && <small>Noch nie korrigiert.</small>}
    </div>
  );
}

export function SavedAnswer({ item, full, open, onOpen, onMore, more = 0, onGoOn, onAgain, onChanged }: {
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
  /** Corrected, reported or restored. */
  onChanged: () => void;
}) {
  const [correcting, setCorrecting] = useState(false);
  const [history, setHistory] = useState(false);
  const { answer, question, project, created } = item;
  const short = full || answer.summary.length === 0 ? answer : { ...answer, sections: [], not_found: [] };
  const cited = new Set([...short.summary, ...short.sections.flatMap((x) => x.items)].flatMap((x) => x.sources));
  const state = stateOf(item);
  return (
    <section className="card answer" aria-label={`Schon beantwortet: ${question}`}>
      <div className="answer-main">
        <div className="answer-head">
          <IconMessage2 size={19} stroke={1.6} aria-hidden />
          <h2>Schon beantwortet</h2>
          <span className={state.warn ? 'saved-state changed' : 'saved-state'}>{state.text}</span>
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
        <button type="button" className="link-button" onClick={() => setCorrecting(true)}>Korrigieren</button>
        {onAgain && <button type="button" className="link-button" onClick={onAgain}>Neu beantworten</button>}
        <span style={{ flex: 1 }} />
        {(full || answer.corrected) && (
          <button type="button" className="link-button" aria-expanded={history} onClick={() => setHistory(!history)}>{history ? 'Verlauf schliessen' : 'Verlauf'}</button>
        )}
        {more > 0 && <button type="button" className="link-button" onClick={onMore}>{more === 1 ? '1 weitere Antwort' : `${more} weitere Antworten`}</button>}
      </div>
      {history && <History item={item} onRestored={onChanged} />}
      {correcting && (
        <CorrectDialog id={item.id} question={question} answer={answer} doubted={item.doubted} onClose={() => setCorrecting(false)}
          onDone={() => {
            setCorrecting(false);
            onChanged();
          }} />
      )}
    </section>
  );
}
