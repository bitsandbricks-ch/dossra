/**
 * Chat with the AI (mock chat-modus/1-chat.png): the person's saved chats on the left, the open one on the right.
 * /chat starts a new one (?projekt=<id> chooses its project), /chat/:id opens one. The server reads the sources of
 * every answer again when a chat is opened, and hides an answer whose sources the person may no longer open.
 */
import { Switch } from '@mantine/core';
import { IconArrowUp, IconLock } from '@tabler/icons-react';
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { searchOptions, type SearchOptions } from '../../api';
import { useMe } from '../../auth';
import { useFeatures } from '../../features';
import { formatDate } from '../../format';
import { askAi, failed, plainAnswer } from '../search/ai';
import { AnswerText, SourcePills } from '../search/AnswerCard';
import { CorrectDialog } from '../search/CorrectDialog';
import { SourcePanel } from '../search/SourcePanel';
import { changeChat, createChat, getChat, listChats, when, type Chat, type ChatDetail, type SavedAnswer } from './api';
import { ChatDialogs, ProjectSelect, type Dialog } from './ChatDialogs';
import { ChatList } from './ChatList';
import './chat.css';

/** A question on its way; with `statt` it replaces that answer. With `error` it went wrong. */
interface Pending {
  question: string;
  statt?: string;
  error?: string;
}

export function ChatPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const ai = useMe().ai === true;
  const { labels } = useFeatures();
  const [chats, setChats] = useState<Chat[] | null>(null);
  const [chat, setChat] = useState<ChatDetail | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [projects, setProjects] = useState<SearchOptions['projects']>([]);
  const [project, setProject] = useState<string | null>(params.get('projekt'));
  // By chat, so an answer arrives in its own chat when another one was opened meanwhile.
  const [pending, setPending] = useState<Record<string, Pending | undefined>>({});
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [open, setOpen] = useState<{ answer: string; n: number } | null>(null);
  const [text, setText] = useState('');
  const [shared, setShared] = useState(true); // of a new chat
  const [starting, setStarting] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const shownId = useRef(id);
  shownId.current = id;

  const loadList = useCallback(() => listChats().then(setChats, (e) => setProblem(failed(e))), []);
  const loadChat = useCallback((chatId: string) => getChat(chatId).then(
    (c) => {
      if (shownId.current === chatId) setChat(c);
    },
    (e) => {
      if (shownId.current === chatId) setProblem(failed(e));
    },
  ), []);
  useEffect(() => {
    void loadList();
    searchOptions().then((o) => setProjects(o.projects), () => setProjects([]));
  }, [loadList]);
  useEffect(() => {
    setChat(null);
    setProblem(null);
    setOpen(null);
    setText('');
    if (id) void loadChat(id);
  }, [id, loadChat]);
  useEffect(() => setProject(params.get('projekt')), [params]);

  const shown = chat?.id === id ? chat : null;
  const now = id ? pending[id] : undefined;
  const waiting = now !== undefined && !now.error;
  // Start at the newest answer, and keep up while asking.
  useEffect(() => {
    if (shown && (!now || !now.statt)) end.current?.scrollIntoView?.({ block: 'end' });
  }, [shown?.id, shown?.answers.length, now?.question]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ask(chatId: string, question: string, statt?: string) {
    const put = (p?: Pending) => setPending((all) => ({ ...all, [chatId]: p }));
    put({ question, statt });
    setOpen(null);
    try {
      await askAi({ q: question, projekt: [], typ: [], quelle: [], jahr: null, ordner: null, unterordner: true, normen: null, chat: chatId, statt });
      await loadChat(chatId);
      put(undefined);
    } catch (e) {
      put({ question, statt, error: failed(e) });
    }
    void loadList();
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const question = text.trim();
    if (question.length < 2 || waiting || starting) return;
    if (id) {
      setText('');
      void ask(id, question);
      return;
    }
    setStarting(true);
    setProblem(null);
    try {
      const made = await createChat(question, project, shared);
      void ask(made.id, question);
      navigate(`/chat/${made.id}`);
    } catch (err) {
      setProblem(failed(err));
    } finally {
      setStarting(false);
    }
  }

  async function share(on: boolean) {
    if (!shown) return setShared(on);
    try {
      await changeChat(shown.id, { shared: on });
      await loadChat(shown.id);
    } catch (e) {
      setProblem(failed(e));
    }
  }

  function done(d: Dialog) {
    setDialog(null);
    void loadList();
    if (d.kind === 'answer') {
      setOpen(null);
      if (id) void loadChat(id);
    } else if (d.chat.id === id) {
      if (d.kind === 'delete') navigate('/chat');
      else void loadChat(id);
    }
  }

  const sources = shown?.answers.find((a) => a.id === open?.answer)?.answer;
  const askable = ai && (!id || shown?.ai === true);
  const place = id ? shown?.project : projects.find((p) => p.id === project);
  const status = now && (
    <div className="card chat-wait" role="status">
      {now.error ? (
        <><b>Keine Antwort.</b> {now.error}{' '}
          <button type="button" className="link-button" onClick={() => id && void ask(id, now.question, now.statt)}>Nochmals versuchen</button></>
      ) : <p className="answer-wait"><span className="spinner" />Liest die passenden Stellen …</p>}
    </div>
  );

  return (
    <div className="chat">
      <ChatList chats={chats} current={id} onAction={(kind, c) => setDialog({ kind, chat: c })} />
      <section className="chat-main" aria-label={shown?.title ?? 'Neuer Chat'}>
        <header className="chat-head">
          <h1>{id ? shown?.title ?? ' ' : 'Neuer Chat'}</h1>
          {shown?.project && <span className="chat-project">{labels.project} {shown.project.number}</span>}
          <span style={{ flex: 1 }} />
          {(!id || shown) && (
            <Switch color="var(--d-waldgruen)" label="Antworten im Büro auffindbar" checked={shown?.shared ?? shared}
              onChange={(e) => void share(e.currentTarget.checked)} />
          )}
        </header>
        <div className="chat-body">
          {problem && <div className="notice error" role="alert">{problem}</div>}
          {!id && (
            <div className="chat-start">
              <h2>Was möchtest du wissen?</h2>
              <p>Die KI liest die passenden Stellen in den Dateien, die du öffnen darfst, und in den Grundlagen. Jede Aussage hat eine Quelle.</p>
              {projects.length > 0 && <ProjectSelect label={`In welchem ${labels.project}?`} projects={projects} value={project} onChange={setProject} />}
            </div>
          )}
          {shown?.answers.map((a) => (
            <Entry key={a.id} entry={a} open={open?.answer === a.id ? open.n : null} busy={waiting} askable={askable}
              status={now?.statt === a.id ? status : undefined} onOpen={(n) => setOpen({ answer: a.id, n })}
              onAgain={() => id && void ask(id, a.question, a.id)} onDelete={() => setDialog({ kind: 'answer', id: a.id })}
              onCorrected={() => {
                setOpen(null);
                if (id) void loadChat(id);
              }} />
          ))}
          {now && !now.statt && <><div className="talk-question">{now.question}</div>{status}</>}
          <div ref={end} className="chat-end" />
        </div>
        <div className="chat-foot">
          {askable ? (
            <form className="talk-form" onSubmit={submit}>
              <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="Frage stellen …" aria-label="Frage stellen" autoFocus />
              <button type="submit" aria-label="Frage senden" disabled={waiting || starting || text.trim().length < 2}><IconArrowUp size={18} aria-hidden /></button>
            </form>
          ) : (!id || shown) && <div className="notice">KI-Antworten sind ausgeschaltet. Deine Chats kannst du weiterhin lesen.</div>}
          <small>
            {askable && `Sucht ${place ? `in ${labels.project} ${place.number}` : 'in allen Dateien, die du öffnen darfst,'} und in den Grundlagen. `}
            Recherchehilfe, keine Prüfung. Massgebend ist das Original.
          </small>
        </div>
      </section>
      {open && sources && (
        <aside className="chat-source">
          <SourcePanel sources={sources.sources} n={open.n} query={sources.words.map((w) => (w.includes(' ') ? `"${w}"` : w)).join(' ')}
            onOpen={(n) => setOpen({ ...open, n })} onClose={() => setOpen(null)} />
        </aside>
      )}
      <ChatDialogs dialog={dialog} projects={projects} onClose={() => setDialog(null)} onDone={done} />
    </div>
  );
}

/** One question with its saved answer. */
function Entry({ entry, open, busy, askable, status, onOpen, onAgain, onDelete, onCorrected }: {
  entry: SavedAnswer;
  open: number | null;
  busy: boolean;
  askable: boolean;
  /** Shown instead of the answer while it is asked again. */
  status?: ReactNode;
  onOpen: (n: number) => void;
  onAgain: () => void;
  onDelete: () => void;
  onCorrected: () => void;
}) {
  const [correcting, setCorrecting] = useState(false);
  const { answer, question, created } = entry;
  const [copied, setCopied] = useState(false);
  const changed = answer?.sources.some((x) => x.changed);
  const copy = () => navigator.clipboard?.writeText(`${question}\n\n${plainAnswer(answer!)}`).then(() => setCopied(true), () => setCopied(false));
  return (
    <>
      <div className="talk-question">{question}</div>
      {status ?? (
        <article className="card chat-answer" aria-label={`Antwort auf: ${question}`}>
          <div className="answer-text">
            {!answer && <p className="chat-gone"><IconLock size={17} stroke={1.7} aria-hidden /> Diese Antwort ist ausgeblendet, weil du nicht alle ihre Quellen öffnen kannst.</p>}
            {answer && !answer.found && <p>Dazu steht nichts in den Dateien und Grundlagen, die du öffnen darfst.</p>}
            {answer?.corrected && <span className="saved-state">Korrigiert am {formatDate(created)}</span>}
            {answer?.found && <AnswerText answer={answer} open={open} onOpen={onOpen} />}
            {changed && <div className="warn-note">Eine Quelle wurde seither geändert. Lass die Frage neu beantworten.</div>}
          </div>
          {answer?.found && <div className="talk-sources"><SourcePills sources={answer.sources} open={open} onOpen={onOpen} /></div>}
          <div className="chat-actions">
            {answer?.found && <button type="button" className="link-button" onClick={copy}>{copied ? 'Kopiert' : 'Kopieren'}</button>}
            {answer?.found && <button type="button" className="link-button" disabled={busy} onClick={() => setCorrecting(true)}>Korrigieren</button>}
            {askable && <button type="button" className="link-button" disabled={busy} onClick={onAgain}>Neu beantworten</button>}
            <button type="button" className="link-button" disabled={busy} onClick={onDelete}>Antwort löschen</button>
            <span className="chat-when">{when(created)}</span>
          </div>
          {correcting && answer && (
            <CorrectDialog id={entry.id} question={question} answer={answer} doubted={null} onClose={() => setCorrecting(false)}
              onDone={() => {
                setCorrecting(false);
                onCorrected();
              }} />
          )}
        </article>
      )}
    </>
  );
}
