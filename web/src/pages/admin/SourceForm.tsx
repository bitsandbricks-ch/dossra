/**
 * The form for a file source (NAS share, later WebDAV, OneDrive …). The fields come from the connector's settings
 * schema, so a new connector shows up here without changes. Passwords are write-only: the field stays empty and
 * "gespeichert" says one is stored; leaving it empty keeps it.
 */
import { NumberInput, PasswordInput, Switch, TagsInput, TextInput } from '@mantine/core';
import { useMemo, useRef, useState, type FormEvent } from 'react';
import { checkSource, type CheckResult, type Provider, type Source, type SourceInput } from './api';
import { CheckLine } from './common';
import { fieldsFromSchema, initialValues, macOpenUrl, parseShareAddress, takesShareAddress, toSettings, type Field } from './settingsForm';

interface Props {
  provider: Provider;
  /** The stored source when editing; absent for a new one. */
  source?: Source;
  groups: string[];
  submitLabel: string;
  onSubmit: (input: SourceInput) => Promise<void>;
}

export function SourceForm({ provider, source, groups, submitLabel, onSubmit }: Props) {
  const fields = useMemo(() => fieldsFromSchema(provider.settings_schema), [provider]);
  const [name, setName] = useState(source?.name ?? '');
  const [values, setValues] = useState(() => initialValues(fields, source?.settings));
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [defaultGroups, setDefaultGroups] = useState<string[]>(source?.default_groups ?? []);
  const [ocr, setOcr] = useState(source?.ocr_enabled ?? true);
  const [ocrImages, setOcrImages] = useState(source?.ocr_images ?? false);
  const [enabled, setEnabled] = useState(source?.enabled ?? true);
  const [address, setAddress] = useState('');
  const auto = useRef({ name: '', openUrl: '' }); // what the address field filled in last
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState<'check' | 'save' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const stored = new Set((source?.secrets ?? []).filter((s) => s.set).map((s) => s.key));
  const set = (key: string, v: Field['initial']) => setValues((old) => ({ ...old, [key]: v }));

  function applyAddress(text: string) {
    setAddress(text);
    const a = parseShareAddress(text);
    if (!a) return;
    // Name and open address follow the pasted address, unless someone typed their own.
    const openUrl = macOpenUrl(a);
    const keepOpenUrl = !('open_url' in values) || (values.open_url !== '' && values.open_url !== auto.current.openUrl);
    const keepName = name !== '' && name !== auto.current.name;
    auto.current = { name: keepName ? auto.current.name : a.share, openUrl: keepOpenUrl ? auto.current.openUrl : openUrl };
    setValues({
      ...values,
      server: a.server,
      share: a.share,
      base_path: a.base_path,
      ...(a.username ? { username: a.username } : {}),
      ...(a.port ? { port: a.port } : {}),
      ...(keepOpenUrl ? {} : { open_url: openUrl }),
    });
    if (!keepName) setName(a.share);
  }

  async function runCheck() {
    setBusy('check');
    setCheck(null);
    try {
      setCheck(await checkSource({ provider_id: provider.id, settings: toSettings(fields, values), secrets, source_id: source?.id }));
    } catch (e) {
      setCheck({ ok: false, detail: (e as Error).message });
    } finally {
      setBusy(null);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy('save');
    setError(null);
    try {
      await onSubmit({ name: name.trim(), provider_id: provider.id, settings: toSettings(fields, values), secrets,
        default_groups: defaultGroups, ocr_enabled: ocr, ocr_images: ocrImages, enabled });
      setSecrets({});
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <form onSubmit={submit} noValidate className="admin-panel-body">
      {takesShareAddress(fields) && (
        <TextInput label="Adresse einfügen" placeholder="smb://nas.buero.local/Projekte"
          description="Aus dem Finder kopieren (Gehe zu > Mit Server verbinden). Füllt Server, Freigabe und Unterordner aus."
          value={address} onChange={(e) => applyAddress(e.currentTarget.value)} />
      )}
      <div className="admin-form-grid">
        <TextInput label="Name" required value={name} onChange={(e) => setName(e.currentTarget.value)}
          description="So heisst die Quelle in Dossra, z. B. «NAS Projekte»." />
        {fields.map((f) => (
          <SettingInput key={f.key} field={f} value={values[f.key]} onChange={(v) => set(f.key, v)} />
        ))}
        {provider.secrets.map((s) => (
          <PasswordInput key={s.key} label={s.label} required={s.required && !stored.has(s.key)}
            description={stored.has(s.key) ? 'Gespeichert (verschlüsselt). Leer lassen, um es zu behalten.' : (s.help ?? 'Wird verschlüsselt gespeichert.')}
            autoComplete="new-password" value={secrets[s.key] ?? ''}
            onChange={(e) => {
              const v = e.currentTarget.value;
              setSecrets((old) => ({ ...old, [s.key]: v }));
            }} />
        ))}
        <TagsInput label="NAS-Gruppen (Standard)" data={groups} value={defaultGroups} onChange={setDefaultGroups}
          description="Wer Dateien ohne eigene Ordnerregel sieht. Leer = niemand, * = alle." placeholder="z. B. projekte" />
      </div>
      <div className="admin-actions">
        <Switch label="Gescannte PDFs mit OCR lesen" checked={ocr} onChange={(e) => setOcr(e.currentTarget.checked)} />
        <Switch label="Text in Bildern erkennen (OCR)" checked={ocrImages}
          description="Aus: Fotos werden über ihre Metadaten gefunden (Datum, Ort, Kamera, Stichwörter)."
          onChange={(e) => setOcrImages(e.currentTarget.checked)} />
        <Switch label="Aktiv" checked={enabled} onChange={(e) => setEnabled(e.currentTarget.checked)} />
      </div>
      <CheckLine result={check} />
      {error && <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>{error}</div>}
      <div className="admin-actions">
        <button type="button" className="open-button" onClick={runCheck} disabled={busy !== null}>
          {busy === 'check' ? 'Teste …' : 'Verbindung testen'}
        </button>
        <button type="submit" className="primary-button" disabled={busy !== null || !name.trim()}>
          {busy === 'save' ? 'Speichert …' : submitLabel}
        </button>
      </div>
    </form>
  );
}

function SettingInput({ field: f, value, onChange }: { field: Field; value: Field['initial']; onChange: (v: Field['initial']) => void }) {
  const common = { label: f.label, description: f.help ?? undefined, required: f.required };
  if (f.kind === 'boolean') {
    return <Switch {...common} checked={Boolean(value)} onChange={(e) => onChange(e.currentTarget.checked)} style={{ alignSelf: 'end' }} />;
  }
  if (f.kind === 'number') {
    return <NumberInput {...common} value={value as number | string} onChange={(v) => onChange(v)} allowDecimal={false} />;
  }
  if (f.kind === 'list') {
    return <TagsInput {...common} value={(value as string[]) ?? []} onChange={onChange} placeholder="Eingabe + Enter" />;
  }
  return <TextInput {...common} value={String(value ?? '')} onChange={(e) => onChange(e.currentTarget.value)} />;
}
