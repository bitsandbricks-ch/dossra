/**
 * Chats tab of a project (mock chat-modus/3-projekt.png): the person's own chats in it, and the saved answers of the
 * office about it, without names, which open on the search page's tab Antworten.
 */
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { NotFoundPage } from '../NotFoundPage';
import { AnswerLinks } from '../chat/AnswerLinks';
import { findAnswers, listChats, questions, when, type Chat, type OfficeAnswer } from '../chat/api';
import { failed } from '../search/ai';
import { getProject, type ProjectDetail } from './api';
import { ProjectTabs } from './ProjectTabs';
import './grundstueck.css';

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
          <Link key={c.id} className="talk-row" to={`/chat/${c.id}`}>
            <span><b>{c.title}</b><small>{questions(c.questions)}</small></span><time>{when(c.updated)}</time>
          </Link>
        ))}
        {chats?.length === 0 && <p className="talk-note">Noch kein Chat zu diesem Projekt.</p>}
      </section>
      <section className="card pj-card" aria-label="Antworten zum Projekt">
        <div className="pj-card-head"><span className="label">Antworten zum Projekt</span></div>
        {answers && <AnswerLinks answers={answers} all />}
        <p className="talk-note">
          {answers?.length === 0 && 'Noch keine. '}Antworten aus dem Büro, ohne Namen. Du siehst nur die, deren Quellen du alle öffnen darfst.
        </p>
      </section>
    </div>
  );
}
