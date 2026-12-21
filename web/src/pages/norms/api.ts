/**
 * Calls for the norm register (/api/norms*). Register only: number, edition, status, the office's own notes and a
 * link to the publisher's viewer. Never norm text (SIA licence, see docs/norms.md).
 */
import { ApiError, del, get, patch, post } from '../../api';

export const NORM_STATUSES = ['gültig', 'ersetzt', 'zurückgezogen', 'Entwurf'] as const;

export interface NormSection {
  ziffer: string;
  titel?: string;
  /** The office's own words, never quoted norm text. */
  notiz?: string;
}

/** One row of the register, as /api/norms returns it. */
export interface Norm {
  id: string;
  code: string;
  edition: string;
  title: string;
  publisher: string;
  status: string;
  valid_from: string | null;
  replaced_by_id: string | null;
  topics: string[];
  keywords: string[];
  sections: NormSection[];
  viewer_url: string | null;
  office_note: string | null;
  /** True once someone in the office checked number, edition and status against the publisher's catalogue. */
  verified: boolean;
  updated: string | null;
}

/** A list row: also how many projects work to this edition. */
export interface NormRow extends Norm {
  projects: number;
}

export interface NormDetail extends Norm {
  projects: { id: string; number: string; name: string; status: string }[];
  editions: { id: string; edition: string; status: string }[];
}

/** What the create and edit forms send. */
export interface NormInput {
  code?: string;
  edition?: string;
  title?: string;
  publisher?: string;
  status?: string;
  valid_from?: string | null;
  topics?: string[];
  keywords?: string[];
  sections?: NormSection[];
  viewer_url?: string | null;
  office_note?: string | null;
  verified?: boolean;
}

export interface NormFilter {
  q?: string;
  status?: string | null;
  publisher?: string | null;
}

export const listNorms = (f: NormFilter = {}) => get<NormRow[]>('/api/norms', { q: f.q, status: f.status, publisher: f.publisher });
export const getNorm = (id: string) => get<NormDetail>(`/api/norms/${encodeURIComponent(id)}`);
export const createNorm = (body: NormInput) => post<Norm>('/api/norms', body);
export const updateNorm = (id: string, body: NormInput) => patch<Norm>(`/api/norms/${encodeURIComponent(id)}`, body);
export const deleteNorm = (id: string) => del<void>(`/api/norms/${encodeURIComponent(id)}`);
export const newEdition = (id: string, body: { edition: string; valid_from?: string | null; title?: string | null }) =>
  post<Norm>(`/api/norms/${encodeURIComponent(id)}/new-edition`, body);

/**
 * Upload a CSV register (columns: code, edition, title, publisher, status, viewer_url, topics, keywords).
 * The shared client only sends JSON, so this one call uses fetch with a form directly.
 */
export async function importCsv(file: File): Promise<{ imported: number }> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch('/api/norms/import', { method: 'POST', credentials: 'same-origin', body: form });
  if (!res.ok) {
    let message = 'Der Import hat nicht geklappt.';
    try {
      const data = await res.json();
      if (typeof data?.detail === 'string') message = data.detail;
    } catch {
      // not JSON: keep the default text
    }
    throw new ApiError(res.status, message);
  }
  return res.json();
}

/** "SIA 358" + "2010" -> "SIA 358:2010" (brand guide). */
export const normLabel = (n: { code: string; edition: string | null }) => (n.edition ? `${n.code}:${n.edition}` : n.code);

/** "Holz; Brandschutz, Fassade" -> ["Holz", "Brandschutz", "Fassade"]. */
export function splitList(s: string): string[] {
  return s.split(/[;,]/).map((x) => x.trim()).filter(Boolean);
}
