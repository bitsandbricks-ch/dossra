/** Saved chats with the AI (/api/chats, docs/ai-answers.md "Chats"). Asking is askAi in pages/search/ai.ts. */
import { del, get, patch, post } from '../../api';
import { formatDate } from '../../format';
import type { Answer } from '../search/ai';

export interface Chat {
  id: string;
  title: string;
  /** How many questions. */
  questions: number;
  updated: string;
  project: { id: string; number: string; name: string } | null;
  /** Others in the office may find its answers. */
  shared: boolean;
}

export interface SavedAnswer {
  id: string;
  question: string;
  created: string;
  /** Null when the person may not open all its sources any more. */
  answer: Answer | null;
}

export interface ChatDetail extends Chat {
  /** AI answers are on, so more can be asked. */
  ai: boolean;
  answers: SavedAnswer[];
}

/** A saved answer of anybody in the office, found in search or on the project page. Nobody is told who asked. */
export interface OfficeAnswer extends SavedAnswer {
  answer: Answer;
  project: Chat['project'];
  /** Set on the person's own answers. */
  chat_id: string | null;
}

/** Answers that fit the words, in these projects; without words all of the projects. */
export const findAnswers = (q: string, projekt: string[], signal?: AbortSignal) => get<OfficeAnswer[]>('/api/answers', { q: q || undefined, projekt }, signal);
/** The own chat with this answer, or a new one that starts with it. */
export const goOn = (id: string) => post<{ chat_id: string }>(`/api/answers/${id}/chat`).then((r) => r.chat_id);

export const listChats = (projekt?: string) => get<Chat[]>('/api/chats', { projekt });
export const getChat = (id: string, signal?: AbortSignal) => get<ChatDetail>(`/api/chats/${id}`, undefined, signal);
export const createChat = (title: string, projekt: string | null, shared = true) => post<Chat>('/api/chats', { title: title.slice(0, 200), projekt, shared });
export const changeChat = (id: string, body: { title?: string; projekt?: string | null; shared?: boolean }) => patch<Chat>(`/api/chats/${id}`, body);
export const deleteChat = (id: string) => del<void>(`/api/chats/${id}`);
export const deleteAnswer = (id: string) => del<void>(`/api/chats/answers/${id}`);

export const questions = (n: number) => `${n} ${n === 1 ? 'Frage' : 'Fragen'}`;

/** "Heute, 09:14" or "18.12.2026". */
export function when(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (d.toDateString() !== now.toDateString()) return formatDate(iso);
  return `Heute, ${d.toLocaleTimeString('de-CH', { hour: '2-digit', minute: '2-digit' })}`;
}
