import type { SettingsSchema } from './api';

/** The smb.share schema as the server sends it (pydantic model_json_schema). */
export const SMB_SCHEMA: SettingsSchema = {
  properties: {
    server: { description: 'NAS-Name oder IP', title: 'Server', type: 'string' },
    share: { description: 'Freigabe', title: 'Share', type: 'string' },
    base_path: { default: '', description: 'Unterordner', title: 'Base Path', type: 'string' },
    username: { description: 'Konto', title: 'Username', type: 'string' },
    port: { default: 445, title: 'Port', type: 'integer' },
    encrypt: { default: false, title: 'Encrypt', type: 'boolean' },
    open_url: { anyOf: [{ type: 'string' }, { type: 'null' }], default: null, title: 'Open Url' },
    exclude: { items: { type: 'string' }, title: 'Exclude', type: 'array' },
  },
  required: ['server', 'share', 'username'],
};
