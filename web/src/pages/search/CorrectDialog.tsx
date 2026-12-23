/**
 * "Antwort korrigieren" (mock chat-modus/6-korrigieren.png): what is right, and the place in a file or Grundlage that
 * says so. The server checks the place and replaces the answer at once, for everybody (docs/ai-answers.md, "Corrections").
 */
import { Modal, Textarea, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { correctAnswer, doubtAnswer, findPages } from '../chat/api';
import { failed, type Answer, type AnswerSource } from './ai';
import { AnswerText } from './AnswerCard';

const squash = (text: string) => text.replace(/\s+/g, ' ').trim().toLowerCase();
const quoted = (x: AnswerSource) => (x.marks.length ? Array.from(x.text).slice(...x.marks[0]).join('') : '');

export function CorrectDialog({ id, question, answer, doubted, onClose, onDone }: {
  id: string;
  question: string;
  answer: Answer;
  /** Somebody has reported it; null when that is not known here. */
  doubted: boolean | null;
  onClose: () => void;
  /** Replaced or reported. */
  onDone: () => void;
}) {
  const [text, setText] = useState(answer.summary.map((x) => x.text).join(' ').replaceAll('**', ''));
  const [source, setSource] = useState<AnswerSource | null>(answer.sources[0] ?? null);
  const [quote, setQuote] = useState(source ? quoted(source) : '');
  const [choosing, setChoosing] = useState(false);
  const [words, setWords] = useState(question);
  const [pages, setPages] = useState<AnswerSource[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!choosing) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      findPages(words, ctrl.signal).then(setPages, (e) => !ctrl.signal.aborted && setError(failed(e)));
    }, 300);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [choosing, words]);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDone();
    } catch (e) {
      setError(failed(e));
      setBusy(false);
    }
  };
  const choose = (x: AnswerSource) => {
    setSource(x);
    setQuote('');
    setChoosing(false);
  };
  /** Words marked in the page's text become the quote. */
  const takeMarked = () => {
    const marked = window.getSelection()?.toString().trim();
    if (marked) setQuote(marked.slice(0, 600));
  };
  const ready = source !== null && text.trim().length > 2 && quote.trim().length > 2;
  const onPage = source !== null && quote.trim().length > 2 && squash(source.text).includes(squash(quote));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready && !busy) void run(() => correctAnswer(id, { text: text.trim(), kind: source.kind, id: source.id, ref: source.ref, quote: quote.trim() }));
  };

  return (
    <Modal opened onClose={onClose} title="Antwort korrigieren" size="lg" radius="lg" centered>
      <form className="correct" onSubmit={submit}>
        <p>{question}</p>
        <div>
          <b>Bisher</b>
          <div className="correct-before answer-text"><AnswerText answer={{ ...answer, sections: [], not_found: [], earlier: [], summary: answer.summary.map((x) => ({ ...x, sources: [] })) }} open={null} onOpen={() => undefined} /></div>
          {answer.sections.length > 0 && <small>Listen und Tabellen der bisherigen Antwort fallen weg. Im Verlauf bleiben sie erhalten.</small>}
        </div>
        <Textarea label="Richtig ist" autosize minRows={2} maxLength={600} value={text} onChange={(e) => setText(e.currentTarget.value)} data-autofocus />
        <div>
          <b>Quelle</b>
          {source && !choosing && (
            <>
              <div className="correct-source">
                <span>{source.label}</span>
                <button type="button" className="link-button" onClick={() => setChoosing(true)}>Andere Seite wählen</button>
              </div>
              <div className="correct-page" role="region" aria-label="Text der Seite" tabIndex={0} onMouseUp={takeMarked}>{source.text}</div>
            </>
          )}
          {(choosing || !source) && (
            <>
              <TextInput aria-label="Seite suchen" placeholder="Stichwörter der richtigen Seite" maxLength={500} value={words}
                onFocus={() => setChoosing(true)} onChange={(e) => setWords(e.currentTarget.value)} />
              <div className="correct-pages">
                {pages?.map((x) => (
                  <button key={`${x.id} ${x.ref}`} type="button" onClick={() => choose(x)}>{x.label}{x.project && <small>{x.project}</small>}</button>
                ))}
                {pages?.length === 0 && <small>Keine Seite gefunden, die du öffnen darfst.</small>}
              </div>
            </>
          )}
        </div>
        {source && !choosing && (
          <div>
            <TextInput label="Stelle, wörtlich" description="Markier sie oben im Text oder tipp sie ab." maxLength={600} value={quote}
              onChange={(e) => setQuote(e.currentTarget.value)} />
            {onPage && <small className="correct-ok">✓ «{quote.trim()}» steht auf dieser Seite.</small>}
          </div>
        )}
        {error && <div className="notice error" role="alert">{error}</div>}
        <div className="correct-foot">
          {doubted !== null && (
            <button type="button" className="link-button" disabled={busy} onClick={() => void run(() => doubtAnswer(id, !doubted))}>
              {doubted ? 'Meldung «fraglich» zurücknehmen' : 'Nur als fraglich melden'}
            </button>
          )}
          <span style={{ flex: 1 }} />
          <button type="button" className="quiet-button" onClick={onClose}>Abbrechen</button>
          <button type="submit" className="primary-button" disabled={busy || !ready || choosing}>Antwort ersetzen</button>
        </div>
      </form>
    </Modal>
  );
}
