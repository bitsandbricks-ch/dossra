/** Calls for privat mode (/api/home, backend api/home.py). docs/privat.md. */
import { del, get, post, put } from '../../api';

export type TaxStatus = 'gefunden' | 'teilweise' | 'fehlt';

export interface TaxItem {
  id: string;
  label: string;
  detail: string;
  /** The detail as entered, without the amounts Dossra adds. */
  base_detail: string | null;
  status: TaxStatus;
  found: number;
  expected: number;
  /** Dossra search syntax; the tax year is added when it runs. */
  query: string;
  files: { id: string; name: string; path: string }[];
}

export interface TaxFolder {
  year: number;
  canton: string | null;
  /** "31.03.2027", or null when the canton is unknown. */
  deadline: string | null;
  ready: number;
  total: number;
  note: string | null;
  links: { label: string; href: string }[];
  items: TaxItem[];
}

export interface Bill {
  id: string;
  name: string;
  creditor: string;
  amount: number | null;
  currency: string;
  due: string | null;
  paid: string | null;
}

export type DeadlineKind = 'ausweis' | 'vertrag' | 'versicherung' | 'garantie';

export interface Deadline {
  id: string;
  kind: DeadlineKind;
  title: string;
  due: string;
  note: string | null;
  document_id: string | null;
  /** "läuft ab 14.04.2027", "bis 02.06.2027 · Quittung + Anleitung". */
  detail: string;
  /** "in 69 T.", "in 4 Mt.", "2027", "heute", "abgelaufen". */
  until: string;
}

export interface OnThisDay {
  years: number;
  label: string;
  folder: string;
  count: number;
  photos: { id: string; name: string }[];
}

export interface Cleanup {
  duplicates: { groups: number; bytes: number };
  screenshots: { count: number; bytes: number };
  backups: { count: number; bytes: number; largest: { name: string; path: string; bytes: number } | null };
}

export interface Start {
  today: string;
  tax: TaxFolder;
  bills: Bill[];
  deadlines: Deadline[];
  photos: OnThisDay | null;
  cleanup: Cleanup;
}

export interface HomeFacts {
  address: string | null;
  found: boolean;
  note: string | null;
  facts: { key: string; label: string; value: string; source: string; map: string }[];
}

export const getStart = () => get<Start>('/api/home/start');
export const getHome = () => get<HomeFacts>('/api/home/zuhause');
export const getTax = () => get<TaxFolder>('/api/home/steuern');
export const taxZipUrl = '/api/home/steuern/zip';
export const updateTaxItem = (id: string, x: { label: string; detail: string | null; query: string; expected: number }) =>
  put<TaxFolder>(`/api/home/steuern/items/${id}`, x);
export const setPaid = (id: string, paid: boolean) => put<{ ok: boolean }>(`/api/home/rechnungen/${id}`, { paid });
export const getDeadlines = () => get<Deadline[]>('/api/home/fristen');
export const addDeadline = (x: { kind: DeadlineKind; title: string; due: string; note?: string | null }) =>
  post<Deadline>('/api/home/fristen', x);
export const deleteDeadline = (id: string) => del<{ ok: boolean }>(`/api/home/fristen/${id}`);
