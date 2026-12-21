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

export const listChats = () => get<Chat[]>('/api/chats');
export const getChat = (id: string, signal?: AbortSignal) => get<ChatDetail>(`/api/chats/${id}`, undefined, signal);
export const createChat = (title: string, projekt: string | null) => post<Chat>('/api/chats', { title: title.slice(0, 200), projekt });
export const changeChat = (id: string, body: { title?: string; projekt?: string | null }) => patch<Chat>(`/api/chats/${id}`, body);
export const deleteChat = (id: string) => del<void>(`/api/chats/${id}`);
export const deleteAnswer = (id: string) => del<void>(`/api/chats/answers/${id}`);

export const questions = (n: number) => `${n} ${n === 1 ? 'Frage' : 'Fragen'}`;

/** "Heute, 09:14" or "18.12.2026". */
export function when(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (d.toDateString() !== now.toDateString()) return formatDate(iso);
  return `Heute, ${d.toLocaleTimeString('de-CH', { hour: '2-digit', minute: '2-digit' })}`;
}
