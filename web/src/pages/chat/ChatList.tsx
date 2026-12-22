/** The person's chats on the left, grouped by project, the last used first. */
import { Menu } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useFeatures } from '../../features';
import { questions, when, type Chat } from './api';

export type ChatAction = 'rename' | 'project' | 'delete';

export function ChatList({ chats, current, onAction }: {
  chats: Chat[] | null;
  current: string | undefined;
  onAction: (action: ChatAction, chat: Chat) => void;
}) {
  const { labels } = useFeatures();
  const [find, setFind] = useState('');
  const f = find.trim().toLowerCase();
  const shown = (chats ?? []).filter((c) => `${c.title} ${c.project?.number ?? ''} ${c.project?.name ?? ''}`.toLowerCase().includes(f));
  const groups = new Map<string, Chat[]>();
  for (const c of shown) {
    const name = c.project ? `${c.project.number} ${c.project.name}` : `Ohne ${labels.project}`;
    groups.set(name, [...(groups.get(name) ?? []), c]);
  }
  return (
    <aside className="chat-list" aria-label="Deine Chats">
      <Link className="primary-button chat-new" to="/chat">Neuer Chat</Link>
      <input className="chat-find" type="search" placeholder="Chats durchsuchen" aria-label="Chats durchsuchen" value={find}
        onChange={(e) => setFind(e.target.value)} />
      {[...groups].map(([name, rows]) => (
        <section key={name} aria-label={name}>
          <div className="label">{name}</div>
          {rows.map((c) => (
            <div key={c.id} className={c.id === current ? 'chat-item on' : 'chat-item'}>
              <Link to={`/chat/${c.id}`} aria-current={c.id === current ? 'page' : undefined}>
                <b>{c.title}</b>
                <small>{when(c.updated)} · {questions(c.questions)}</small>
              </Link>
              <Menu position="bottom-end" shadow="md" radius="md">
                <Menu.Target><button type="button" className="chat-dots" aria-label={`Aktionen für ${c.title}`}>···</button></Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item onClick={() => onAction('rename', c)}>Umbenennen</Menu.Item>
                  <Menu.Item onClick={() => onAction('project', c)}>{labels.project} ändern</Menu.Item>
                  <Menu.Item color="red" onClick={() => onAction('delete', c)}>Löschen</Menu.Item>
                </Menu.Dropdown>
              </Menu>
            </div>
          ))}
        </section>
      ))}
      {chats !== null && shown.length === 0 && <p className="chat-none">{f ? 'Nichts gefunden.' : 'Noch keine Chats.'}</p>}
      <p className="chat-private">Deine Chats siehst nur du. Einzelne Antworten finden auch andere im Büro, ohne Namen und nur, wenn sie alle Quellen öffnen dürfen.</p>
    </aside>
  );
}
