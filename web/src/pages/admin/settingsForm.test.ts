import { describe, expect, it } from 'vitest';
import { SMB_SCHEMA } from './fixtures';
import { fieldsFromSchema, formatInterval, initialValues, macOpenUrl, parseShareAddress, takesShareAddress, toSettings } from './settingsForm';

describe('fieldsFromSchema', () => {
  it('turns the connector schema into German form fields', () => {
    const f = fieldsFromSchema(SMB_SCHEMA);
    expect(f.map((x) => [x.key, x.kind, x.required])).toEqual([
      ['server', 'text', true], ['share', 'text', true], ['base_path', 'text', false], ['username', 'text', true],
      ['port', 'number', false], ['encrypt', 'boolean', false], ['open_url', 'text', false], ['exclude', 'list', false],
    ]);
    expect(f.find((x) => x.key === 'share')!.label).toBe('Freigabe');
    expect(f.find((x) => x.key === 'open_url')!.nullable).toBe(true);
    expect(takesShareAddress(f)).toBe(true);
  });

  it('labels unknown fields with the schema title', () => {
    const f = fieldsFromSchema({ properties: { tenant_id: { title: 'Tenant Id', type: 'string' } } });
    expect(f[0].label).toBe('Tenant Id');
    expect(takesShareAddress(f)).toBe(false);
  });
});

describe('toSettings', () => {
  it('sends typed values and leaves empty optional fields to the server', () => {
    const f = fieldsFromSchema(SMB_SCHEMA);
    const v = { ...initialValues(f), server: ' nas ', share: 'Projekte', username: 'dossra', exclude: ['*.bak', ' '] };
    expect(toSettings(f, v)).toEqual({ server: 'nas', share: 'Projekte', username: 'dossra', port: 445, encrypt: false,
      open_url: null, exclude: ['*.bak'] });
  });

  it('starts from the stored settings when editing', () => {
    const f = fieldsFromSchema(SMB_SCHEMA);
    expect(initialValues(f, { server: 'nas', port: 1445, open_url: null }).port).toBe(1445);
    expect(initialValues(f, { open_url: null }).open_url).toBe('');
  });
});

describe('parseShareAddress', () => {
  it('reads Finder addresses', () => {
    expect(parseShareAddress('smb://dossra@nas.buero.local/Projekte/2024/Wettbewerbe')).toEqual({
      server: 'nas.buero.local', share: 'Projekte', base_path: '2024/Wettbewerbe', username: 'dossra' });
    expect(parseShareAddress('smb://nas:1445/Gemeinsame%20Dateien')).toEqual({ server: 'nas', share: 'Gemeinsame Dateien', base_path: '', port: 1445 });
  });

  it('reads Windows addresses and plain server/share', () => {
    expect(parseShareAddress('\\\\NAS01\\Projekte\\Archiv')).toEqual({ server: 'NAS01', share: 'Projekte', base_path: 'Archiv' });
    expect(parseShareAddress('nas/Projekte')).toEqual({ server: 'nas', share: 'Projekte', base_path: '' });
  });

  it('needs at least a server and a share', () => {
    expect(parseShareAddress('smb://nas')).toBeNull();
    expect(parseShareAddress('')).toBeNull();
  });

  it('builds the open address for the Mac', () => {
    expect(macOpenUrl({ server: 'nas', share: 'Projekte', base_path: 'Ä 1' })).toBe('smb://nas/Projekte/%C3%84%201');
  });
});

it('formats intervals', () => {
  expect(formatInterval(900)).toBe('15 Min.');
  expect(formatInterval(86400)).toBe('1 Tag');
  expect(formatInterval(7200)).toBe('2 Std.');
});
