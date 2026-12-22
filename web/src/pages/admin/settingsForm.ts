/**
 * Turns a connector's settings schema (`settings_schema` from /api/admin/providers) into form fields, and the
 * form values back into settings. A new connector needs no change here: its pydantic Settings model is the form.
 *
 * Supported field types: text, number, yes/no, list of texts, and "text or empty". Anything else is shown as
 * text and sent as typed.
 */
import type { SchemaProperty, SettingsSchema } from './api';

export type FieldKind = 'text' | 'number' | 'boolean' | 'list';

export interface Field {
  key: string;
  label: string;
  help: string | null;
  kind: FieldKind;
  required: boolean;
  /** Empty in the form means null (not "") for this field. */
  nullable: boolean;
  initial: string | number | boolean | string[];
}

/** German labels for setting names that every SMB / WebDAV / cloud connector tends to have. */
const LABELS: Record<string, string> = {
  server: 'Server',
  share: 'Freigabe',
  base_path: 'Unterordner',
  username: 'Benutzername',
  port: 'Port',
  encrypt: 'Verschlüsselung erzwingen',
  open_url: 'Adresse zum Öffnen',
  exclude: 'Ausschliessen (Muster)',
  root_path: 'Ordner im Container',
  url: 'Adresse',
  domain: 'Domäne',
};

function kindOf(p: SchemaProperty): { kind: FieldKind; nullable: boolean } {
  const types = p.anyOf ? p.anyOf.map((t) => t.type) : [p.type];
  const nullable = types.includes('null');
  const t = types.find((x) => x && x !== 'null');
  if (t === 'boolean') return { kind: 'boolean', nullable };
  if (t === 'integer' || t === 'number') return { kind: 'number', nullable };
  if (t === 'array') return { kind: 'list', nullable };
  return { kind: 'text', nullable };
}

function emptyValue(kind: FieldKind): Field['initial'] {
  if (kind === 'boolean') return false;
  if (kind === 'list') return [];
  return '';
}

/** The form fields of a schema, in the order the connector declares them. */
export function fieldsFromSchema(schema: SettingsSchema): Field[] {
  const required = new Set(schema.required ?? []);
  return Object.entries(schema.properties ?? {}).map(([key, p]) => {
    const { kind, nullable } = kindOf(p);
    const d = p.default;
    const initial = d === undefined || d === null ? emptyValue(kind) : (d as Field['initial']);
    return { key, label: LABELS[key] ?? p.title ?? key, help: p.description ?? null, kind, required: required.has(key), nullable, initial };
  });
}

/** Start values: the stored settings of a source, or the schema defaults for a new one. */
export function initialValues(fields: Field[], stored?: Record<string, unknown>): Record<string, Field['initial']> {
  const out: Record<string, Field['initial']> = {};
  for (const f of fields) {
    const v = stored?.[f.key];
    out[f.key] = v === undefined || v === null ? f.initial : (v as Field['initial']);
  }
  return out;
}

/** Form values -> settings for the server. Empty optional fields are left out (server default) or sent as null. */
export function toSettings(fields: Field[], values: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    const v = values[f.key];
    if (f.kind === 'text') {
      const s = String(v ?? '').trim();
      if (s) out[f.key] = s;
      else if (f.required) out[f.key] = '';
      else if (f.nullable) out[f.key] = null;
    } else if (f.kind === 'number') {
      if (v === '' || v === undefined || v === null) {
        if (f.nullable) out[f.key] = null;
      } else out[f.key] = Number(v);
    } else if (f.kind === 'list') {
      out[f.key] = Array.isArray(v) ? v.map((x) => String(x).trim()).filter(Boolean) : [];
    } else {
      out[f.key] = Boolean(v);
    }
  }
  return out;
}

export interface ShareAddress {
  server: string;
  share: string;
  base_path: string;
  username?: string;
  port?: number;
}

/**
 * Reads a share address as people copy it from Finder or Windows, so nobody has to split it by hand:
 * `smb://dossra@nas.buero.local/Projekte/2024`, `nas.buero.local/Projekte`, `\\nas\Projekte\2024`.
 * Returns null when there is no server and share in it.
 */
export function parseShareAddress(input: string): ShareAddress | null {
  let s = input.trim();
  if (!s) return null;
  let username: string | undefined;
  let port: number | undefined;
  if (s.startsWith('\\\\')) s = s.slice(2).replace(/\\/g, '/');
  else s = s.replace(/^(smb|cifs):\/\//i, '').replace(/\\/g, '/');
  const at = s.indexOf('@');
  const slash = s.indexOf('/');
  if (at > 0 && (slash < 0 || at < slash)) {
    username = decodeURIComponent(s.slice(0, at).split(';').pop()!.split(':')[0]);
    s = s.slice(at + 1);
  }
  const parts = s.split('/').filter(Boolean).map((p) => {
    try {
      return decodeURIComponent(p);
    } catch {
      return p;
    }
  });
  if (parts.length < 2) return null;
  let server = parts[0];
  const m = server.match(/^(.+):(\d+)$/);
  if (m) {
    server = m[1];
    port = Number(m[2]);
  }
  const out: ShareAddress = { server, share: parts[1], base_path: parts.slice(2).join('/') };
  if (username) out.username = username;
  if (port) out.port = port;
  return out;
}

/** A connector that reads a share (server + share fields) gets the "paste an address" field. */
export function takesShareAddress(fields: Field[]): boolean {
  const keys = new Set(fields.map((f) => f.key));
  return keys.has('server') && keys.has('share');
}

/** The smb:// address for the Mac, so "Öffnen" in the search results opens the file in Finder. */
export function macOpenUrl(a: ShareAddress): string {
  const tail = [a.share, ...a.base_path.split('/').filter(Boolean)].map(encodeURIComponent).join('/');
  return `smb://${a.server}/${tail}`;
}

/** "86400" -> "1 Tag", "900" -> "15 Min." */
export function formatInterval(seconds: number | null): string {
  if (!seconds) return '';
  if (seconds % 86400 === 0) return seconds === 86400 ? '1 Tag' : `${seconds / 86400} Tage`;
  if (seconds % 3600 === 0) return `${seconds / 3600} Std.`;
  if (seconds % 60 === 0) return `${seconds / 60} Min.`;
  return `${seconds} Sek.`;
}

/** The share address of stored settings, the way people write it: smb://nas/Projekte/2024. Empty without a share. */
export function shareAddressOf(values: Record<string, unknown>): string {
  const server = String(values.server ?? '').trim();
  const share = String(values.share ?? '').trim();
  if (!server || !share) return '';
  const port = values.port && Number(values.port) !== 445 ? `:${values.port}` : '';
  const tail = [share, ...String(values.base_path ?? '').split('/').filter(Boolean)].join('/');
  return `smb://${server}${port}/${tail}`;
}

/** Name of a copy: "NAS Projekte" with share Projekte → Administration gives "NAS Administration", else "… (Kopie)". */
export function copyName(name: string, oldPart: string, newPart: string): string {
  if (oldPart && newPart && oldPart !== newPart && name.includes(oldPart)) return name.split(oldPart).join(newPart);
  return newPart && newPart !== oldPart ? `${name} (${newPart})` : `${name} (Kopie)`;
}
