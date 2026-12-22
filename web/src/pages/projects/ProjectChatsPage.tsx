/**
 * Chats tab of a project (mock chat-modus/3-projekt.png): the person's own chats in it, and the saved answers of the
 * office about it, without names, which open on the search page's tab Antworten.
 */
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { formatDate } from '../../format';
import { NotFoundPage } from '../NotFoundPage';
import { findAnswers, listChats, questions, when, type Chat, type OfficeAnswer } from '../chat/api';
import { failed } from '../search/ai';
import { stateOf } from '../search/SavedAnswers';
import { getProject, type ProjectDetail } from './api';
import { ProjectTabs } from './ProjectTabs';
import './grundstueck.css';

const stateNote = (x: OfficeAnswer) => stateOf(x).text.replace(/^Quellen? /, '').replace(/^./, (c) => c.toLowerCase());

export function ProjectChatsPage() {
  const { id = '' } = useParams();
  const [p, setP] = useState<ProjectDetail | null | undefined>(undefined);
  const [chats, setChats] = useState<Chat[] | null>(null);
  const [answers, setAnswers] = useState<OfficeAnswer[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const fail = (e: unknown) => setError(failed(e));
    getProject(id).then(setP, () => setP(null));
    listChats(id).then(setChats, fail);
    findAnswers('', [id]).then(setAnswers, fail);
  }, [id]);

  if (p === undefined) return <div className="label">Lädt …</div>;
  if (p === null) return <NotFoundPage />;
  return (
    <div className="gs">
      <div className="gs-head">
        <span className="gs-nr">{p.number}</span>
        <h1>{p.name}</h1>
        <span style={{ flex: 1 }} />
        <ProjectTabs projectId={p.id} parts={p.type_info.parts} />
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <section className="card pj-card" aria-label="Deine Chats">
        <div className="pj-card-head">
          <span className="label">Deine Chats</span>
          <Link className="open-button" to={`/chat?projekt=${p.id}`}>Neuer Chat zu {p.number}</Link>
        </div>
        {chats?.map((c) => (
          <Link key={c.id} className="pj-chat" to={`/chat/${c.id}`}>
            <span><b>{c.title}</b><small>{questions(c.questions)}</small></span><time>{when(c.updated)}</time>
          </Link>
        ))}
        {chats?.length === 0 && <p className="pj-chat-note">Noch kein Chat zu diesem Projekt.</p>}
      </section>
      <section className="card pj-card" aria-label="Antworten zum Projekt">
        <div className="pj-card-head"><span className="label">Antworten zum Projekt</span></div>
        {answers?.map((x) => (
          <Link key={x.id} className="pj-chat" to={`/?${new URLSearchParams({ q: x.question, projekt: p.id, tab: 'antworten' })}`}>
            <span>
              <b>{x.question}</b>
              <small>{x.answer.sources.length} {x.answer.sources.length === 1 ? 'Quelle' : 'Quellen'} · {stateNote(x)}</small>
            </span>
            <time>{formatDate(x.created)}</time>
          </Link>
        ))}
        <p className="pj-chat-note">
          {answers?.length === 0 && 'Noch keine. '}Antworten aus dem Büro, ohne Namen. Du siehst nur die, deren Quellen du alle öffnen darfst.
        </p>
      </section>
    </div>
  );
}
