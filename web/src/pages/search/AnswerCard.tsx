/**
 * "Antwort aus euren Dateien und Grundlagen" above the results (board "Idee 23"): sentences with their sources, what
 * was not found, the list of sources, norms the AI did not read, and what was sent. A click on a source shows its
 * place on the right (SourcePanel.tsx).
 */
import { Modal } from '@mantine/core';
import { IconMessage2 } from '@tabler/icons-react';
import { useState, type ReactNode } from 'react';
import { fullTitle, passages, standOf, type Answer, type AnswerSource } from './ai';

/** The model may set a value in **bold**; everything else stays plain text. */
function withBold(text: string): ReactNode[] {
  return text.split(/\*\*(.+?)\*\*/).map((t, i) => (i % 2 ? <b key={i}>{t}</b> : t));
}

export function AnswerCard({ answer, error, open, onOpen, onHide, onRetry }: {
  /** Null while the AI is still writing. */
  answer: Answer | null;
  error: string | null;
  /** Number of the source shown on the right. */
  open: number | null;
  onOpen: (n: number) => void;
  onHide: () => void;
  onRetry?: () => void;
}) {
  const [showSent, setShowSent] = useState(false);
  const cite = (x: AnswerSource) => (
    <button key={x.n} type="button" className={x.n === open ? 'cite current' : 'cite'} onClick={() => onOpen(x.n)}
      aria-label={`Quelle ${x.n}: ${x.label}`}>
      {x.label}
    </button>
  );

  return (
    <section className="card answer" aria-label="Antwort der KI" aria-busy={!answer && !error}>
      <div className="answer-main">
        <div className="answer-head">
          <IconMessage2 size={19} stroke={1.6} aria-hidden />
          <h2>Antwort aus euren Dateien und Grundlagen</h2>
          <span className="tag">KI</span>
          <span style={{ flex: 1 }} />
          <button type="button" className="link-button" onClick={onHide}>Ausblenden</button>
        </div>
        <div aria-live="polite" className="answer-text">
          {!answer && !error && <p className="answer-wait"><span className="spinner" />Liest die passenden Stellen …</p>}
          {error && (
            <p>
              <b>Keine Antwort.</b> {error}{' '}
              {onRetry && <button type="button" className="link-button" onClick={onRetry}>Nochmals versuchen</button>}
            </p>
          )}
          {answer?.found && (
            <p>
              {answer.claims.map((c, i) => (
                <span key={i}>{withBold(c.text)} {c.sources.map((n) => <span key={n}>{cite(answer.sources[n - 1])} </span>)}</span>
              ))}
            </p>
          )}
          {answer && !answer.found && (
            <>
              <p><b>Nicht gefunden.</b> In den Dateien und Grundlagen, die du öffnen darfst, steht keine Antwort dazu.</p>
              {answer.nearest.length > 0 && <p className="answer-nearest">Am nächsten: {answer.nearest.map(cite)}</p>}
            </>
          )}
          {answer?.found && answer.not_found.length > 0 && (
            <div className="warn-note"><b>Nicht gefunden:</b> {answer.not_found.join(' ')}</div>
          )}
        </div>
      </div>
      {answer && answer.sources.length > 0 && (
        <div className="answer-sources">
          <div className="answer-sources-head">
            <b>{answer.sources.length} {answer.sources.length === 1 ? 'Quelle' : 'Quellen'}</b> Klick öffnet die Stelle rechts
          </div>
          {answer.sources.map((x) => (
            <button key={x.n} type="button" className={x.n === open ? 'answer-row current' : 'answer-row'}
              aria-pressed={x.n === open} onClick={() => onOpen(x.n)}>
              <span><span className="ext">{x.ext || (x.kind === 'norm' ? 'Norm' : 'Datei')}</span></span>
              <span className="answer-row-title"><b>{fullTitle(x)}</b>{x.project && <span> · {x.project}</span>}</span>
              <span className="answer-row-stand">{standOf(x)}</span>
              <span className="mono">{x.page}</span>
              <span className="answer-row-open">{x.n === open ? 'Offen' : 'Ansehen'}</span>
            </button>
          ))}
        </div>
      )}
      {answer?.unread.map((n) => (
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
      {answer && (
        <div className="answer-foot">
          <b>Recherchehilfe, keine Prüfung, ob etwas einer Norm entspricht. Massgebend ist das Original.</b>
          <span>
            Nur aus Dateien, die du auf dem NAS öffnen darfst.{' '}
            {answer.sent.length === 0 ? 'Keine passende Textstelle, darum wurde nichts an die KI gesendet.' : (
              <>
                KI: {answer.provider}, {answer.place}. Gesendet: deine Frage und {passages(answer.sent.length)}.{' '}
                <button type="button" className="link-button" onClick={() => setShowSent(true)}>Ansehen</button>
              </>
            )}
          </span>
          {answer.more && <span>Die KI hat nur die passendsten Stellen gelesen. Weitere Treffer stehen unten.</span>}
          {answer.dropped > 0 && (
            <span>{answer.dropped === 1 ? 'Ein Satz' : `${answer.dropped} Sätze`} ohne gültigen Beleg weggelassen.</span>
          )}
        </div>
      )}
      <Modal opened={showSent} onClose={() => setShowSent(false)} title="An die KI gesendet" size="xl" radius="lg" centered>
        {answer && (
          <div className="answer-sent">
            <div><div className="label">Frage</div>{answer.question}</div>
            {answer.sent.map((x, i) => (
              <div key={i}>
                <div className="label">Textstelle {i + 1}</div>
                <div className="mono">{x.label}</div>
                <div className="page-text">{x.text}</div>
              </div>
            ))}
          </div>
        )}
      </Modal>
    </section>
  );
}
