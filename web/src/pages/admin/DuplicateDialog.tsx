/**
 * "Quelle duplizieren" (board "Idee 24"): a copy of a source that differs in one thing, usually the share. Server,
 * account, password, default groups, OCR and exclusions are taken over by the server; folder rules only on request,
 * because another share rarely has the same folders.
 */
import { Modal, TextInput } from '@mantine/core';
import { useMemo, useState } from 'react';
import { checkSource, duplicateSource, type CheckResult, type Provider, type Source } from './api';
import { CheckLine } from './common';
import { copyName, fieldsFromSchema, takesShareAddress } from './settingsForm';

interface Props {
  source: Source | null;
  provider: Provider | undefined;
  onClose: () => void;
  onDone: (copy: Source, queued: boolean) => void;
}

export function DuplicateDialog({ source, provider, onClose, onDone }: Props) {
  return (
    <Modal radius="lg" size="lg" opened={source !== null} onClose={onClose} centered title="Quelle duplizieren">
      {source && provider && <DuplicateForm key={source.id} source={source} provider={provider} onClose={onClose} onDone={onDone} />}
      {source && !provider && <p>Der Anschluss «{source.provider_id}» ist auf diesem Server nicht installiert.</p>}
    </Modal>
  );
}

function DuplicateForm({ source, provider, onClose, onDone }: { source: Source; provider: Provider; onClose: () => void; onDone: Props['onDone'] }) {
  const fields = useMemo(() => fieldsFromSchema(provider.settings_schema), [provider]);
  const share = takesShareAddress(fields);
  // What usually differs: the share and its subfolder, or for other connectors the first required text field.
  const mainKey = share ? 'share' : (fields.find((f) => f.required && f.kind === 'text')?.key ?? fields[0]?.key ?? '');
  const mainField = fields.find((f) => f.key === mainKey);
  const oldMain = String(source.settings[mainKey] ?? '');
  const [main, setMain] = useState(oldMain);
  const [sub, setSub] = useState(share ? String(source.settings.base_path ?? '') : '');
  const [name, setName] = useState<string | null>(null); // null = follows the share
  const [copyRules, setCopyRules] = useState(false);
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState<'check' | 'save' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const shownName = name ?? copyName(source.name, oldMain.split('/').pop() ?? oldMain, main.trim().split('/').pop() ?? main.trim());
  const settings = () => ({ ...source.settings, [mainKey]: main.trim(), ...(share ? { base_path: sub.trim() } : {}),
    // The open address belongs to the old share; the copy gets none rather than a wrong one.
    ...('open_url' in source.settings ? { open_url: null } : {}) });
  const taken = takenOver(source, provider, mainKey);

  async function test() {
    setBusy('check');
    setCheck(null);
    try {
      setCheck(await checkSource({ provider_id: source.provider_id, settings: settings(), secrets: {}, source_id: source.id }));
    } catch (e) {
      setCheck({ ok: false, detail: (e as Error).message });
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    setBusy('save');
    setError(null);
    try {
      const copy = await duplicateSource(source.id, { name: shownName.trim(), settings: settings(), copy_rules: copyRules });
      onDone(copy, copy.queued);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  }

  return (
    <div className="dup-form">
      <p className="dup-intro">Kopie von <b>{source.name}</b>. Ändere nur, was anders ist, zum Beispiel die Freigabe.</p>
      <TextInput data-autofocus label={mainField?.label ?? 'Freigabe'} value={main} onChange={(e) => setMain(e.currentTarget.value)}
        description={share ? 'Die Freigabe auf dem NAS, so wie im Finder.' : (mainField?.help ?? undefined)} required />
      <div className="dup-grid">
        <TextInput label="Name" value={shownName} onChange={(e) => setName(e.currentTarget.value)}
          description={name === null ? 'folgt der Freigabe' : undefined} />
        {share && (
          <TextInput label="Unterordner" value={sub} placeholder="ganze Freigabe" onChange={(e) => setSub(e.currentTarget.value)} />
        )}
      </div>
      <div>
        <div className="mod-label">Wird übernommen</div>
        <dl className="dup-taken">
          {taken.map(([k, v]) => (
            <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
          ))}
        </dl>
      </div>
      {source.rules > 0 && (
        <label className="dup-check">
          <input type="checkbox" checked={copyRules} onChange={(e) => setCopyRules(e.currentTarget.checked)} />
          <span>
            Ordnerregeln übernehmen ({source.rules} {source.rules === 1 ? 'Regel' : 'Regeln'})
            <small>Nur sinnvoll, wenn die Ordner auf der neuen Freigabe gleich heissen.</small>
          </span>
        </label>
      )}
      <CheckLine result={check} />
      {error && <div role="alert" className="admin-check fail">{error}</div>}
      <div className="admin-actions" style={{ justifyContent: 'flex-end' }}>
        <button type="button" className="ghost-button" onClick={onClose}>Abbrechen</button>
        <button type="button" className="open-button" onClick={test} disabled={busy !== null || !main.trim()}>
          {busy === 'check' ? 'Teste …' : 'Verbindung testen'}
        </button>
        <button type="button" className="primary-button" onClick={save} disabled={busy !== null || !main.trim() || !shownName.trim()}>
          {busy === 'save' ? 'Legt an …' : 'Kopie anlegen und lesen'}
        </button>
      </div>
    </div>
  );
}

/** The settings the copy keeps, as label/value pairs (never a secret's value). */
function takenOver(source: Source, provider: Provider, mainKey: string): [string, string][] {
  const out: [string, string][] = [];
  const labels = Object.fromEntries(fieldsFromSchema(provider.settings_schema).map((f) => [f.key, f.label]));
  for (const key of ['server', 'username', 'root_path', 'url', 'domain']) {
    const v = source.settings[key];
    if (key !== mainKey && v) out.push([labels[key] ?? key, String(v)]);
  }
  for (const s of source.secrets) out.push([s.label, s.set ? 'übernommen' : 'fehlt']);
  out.push(['Standardgruppen', source.default_groups.join(', ') || 'niemand']);
  const exclude = (source.settings.exclude as string[] | undefined) ?? [];
  out.push(['OCR und Ausschlüsse', `${source.ocr_enabled ? 'OCR an' : 'OCR aus'}${exclude.length ? `, ${exclude.join(', ')}` : ''}`]);
  return out;
}
