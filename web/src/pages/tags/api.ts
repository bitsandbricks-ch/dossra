/** Calls for tags (/api/tags, docs/tags.md). */
import { del, get, patch, post, put, withParams } from '../../api';

export interface TagRef {
  id: string;
  name: string;
  /** From the top: "Projekt › Phase › Plan". */
  path: string;
}

export interface Tag extends TagRef {
  parent_id: string | null;
  /** 0 at the top of the tree. */
  level: number;
  /** Files with this tag or one below it that this person can see. */
  files: number;
  can_edit: boolean;
}

/** In the order of the tree: a tag, then everything below it. */
export const listTags = () => get<Tag[]>('/api/tags');
/** "Projekt > Phase > Plan": missing levels are created, an existing tag comes back as it is. Starts below `parent_id`. */
export const createTag = (path: string, parent_id: string | null = null) => post<TagRef>('/api/tags', { path, parent_id });
export const changeTag = (id: string, body: { name: string; parent_id: string | null }) => patch<TagRef>(`/api/tags/${id}`, body);
export const deleteTag = (id: string) => del<void>(`/api/tags/${id}`);

/** Both answer with the tags the file has now. */
export const tagFile = (tagId: string, fileId: string) => put<TagRef[]>(`/api/tags/${tagId}/files/${encodeURIComponent(fileId)}`);
export const untagFile = (tagId: string, fileId: string) => del<TagRef[]>(`/api/tags/${tagId}/files/${encodeURIComponent(fileId)}`);

/** The search page with every file of a tag, newest first. */
export const tagHref = (id: string, searchPath = '/') => withParams(searchPath, { q: '*', tag: id });

/** What someone typed as the server writes it: "projekt>plan " -> "projekt › plan". */
export const tagPath = (typed: string) => typed.split(/[>›]/).map((x) => x.trim().replace(/\s+/g, ' ')).join(' › ');
