/**
 * The form for a file source (NAS share, later WebDAV, OneDrive …), in sections (board "Idee 24b"): Verbindung, Lesen,
 * Wer sieht was, Öffnen auf dem Mac, and a save bar that says what is not saved yet.
 *
 * The fields come from the connector's settings schema, so a new connector shows up here without changes: `exclude`
 * goes to Lesen, `open_url` to Öffnen auf dem Mac, `username` next to the password, everything else to Verbindung.
 * A share connector (server + share) gets one address field instead; its parts open with "Einzeln bearbeiten".
 * Passwords are write-only: the field stays empty and says one is stored; leaving it empty keeps it.
 */
import { NumberInput, PasswordInput, Switch, TagsInput, TextInput } from '@mantine/core';
import { useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { SwitchRow } from './FeaturesPage';
import { checkSource, type CheckResult, type Provider, type Source, type SourceInput } from './api';
import { CheckLine } from './common';
import {
  fieldsFromSchema, initialValues, macOpenUrl, parseShareAddress, shareAddressOf, takesShareAddress, toSettings, type Field,
} from './settingsForm';

interface Props {
  provider: Provider;
  /** The stored source when editing; absent for a new one. */
  source?: Source;
  groups: string[];
  submitLabel: string;
  onSubmit: (input: SourceInput) => Promise<void>;
  /** Folder rules, shown inside "Wer sieht was" (edit page only). */
  rules?: ReactNode;
  /** Shown after "Verbindung testen" (e.g. a message from the page). */
  status?: ReactNode;
}

const OWN_SECTION = new Set(['exclude', 'open_url', 'username']);

export function SourceForm({ provider, source, groups, submitLabel, onSubmit, rules, status }: Props) {
  const fields = useMemo(() => fieldsFromSchema(provider.settings_schema), [provider]);
  const share = takesShareAddress(fields);
  const start = useMemo(() => ({
    name: source?.name ?? '',
    values: initialValues(fields, source?.settings),
    groups: source?.default_groups ?? [],
    ocr: source?.ocr_enabled ?? true,
    ocrImages: source?.ocr_images ?? false,
    enabled: source?.enabled ?? true,
  }), [fields, source]);
  const [name, setName] = useState(start.name);
  const [values, setValues] = useState(start.values);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [defaultGroups, setDefaultGroups] = useState<string[]>(start.groups);
  const [ocr, setOcr] = useState(start.ocr);
  const [ocrImages, setOcrImages] = useState(start.ocrImages);
  const [enabled, setEnabled] = useState(start.enabled);
  const [address, setAddress] = useState(() => shareAddressOf(start.values));
  const [details, setDetails] = useState(!share);
  const auto = useRef({ name: '', openUrl: '' }); // what the address field filled in last
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState<'check' | 'save' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const stored = new Set((source?.secrets ?? []).filter((s) => s.set).map((s) => s.key));
  const field = (key: string) => fields.find((f) => f.key === key);
  const set = (key: string, v: Field['initial']) => {
    const next = { ...values, [key]: v };
    setValues(next);
    if (share && ['server', 'share', 'base_path', 'port'].includes(key)) setAddress(shareAddressOf(next));
  };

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

  // What differs from the stored source, in words, for the save bar.
  const changes: string[] = [];
  if (name !== start.name) changes.push('Name');
  for (const f of fields) {
    if (JSON.stringify(values[f.key]) !== JSON.stringify(start.values[f.key])) changes.push(f.label);
  }
  for (const s of provider.secrets) if (secrets[s.key]) changes.push(s.label);
  if (JSON.stringify(defaultGroups) !== JSON.stringify(start.groups)) changes.push('Standardgruppen');
  if (ocr !== start.ocr) changes.push('OCR');
  if (ocrImages !== start.ocrImages) changes.push('OCR für Bilder');
  if (enabled !== start.enabled) changes.push('Aktiv');

  function discard() {
    setName(start.name);
    setValues(start.values);
    setSecrets({});
    setDefaultGroups(start.groups);
    setOcr(start.ocr);
    setOcrImages(start.ocrImages);
    setEnabled(start.enabled);
    setAddress(shareAddressOf(start.values));
    setError(null);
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

  const connection = fields.filter((f) => !OWN_SECTION.has(f.key));
  const missingSecret = (key: string) => source !== undefined && !stored.has(key) && !secrets[key];
  const exclude = field('exclude');
  const openUrl = field('open_url');
  const username = field('username');

  return (
    <form onSubmit={submit} noValidate className="src-form">
      <section className="card fx-card src-section" aria-labelledby="src-conn">
        <h2 id="src-conn" className="fx-title">Verbindung</h2>
        {share && <p className="fx-intro">Adresse aus dem Finder einfügen (Gehe zu › Mit Server verbinden). Dossra zerlegt sie selbst.</p>}
        <TextInput label="Name in Dossra" required value={name} onChange={(e) => setName(e.currentTarget.value)}
          description="So heisst die Quelle in der Suche, z. B. «NAS Projekte»." />
        {share && (
          <>
            <TextInput label="Adresse" placeholder="smb://nas.buero.local/Projekte" value={address}
              classNames={{ input: 'mono-input' }} onChange={(e) => applyAddress(e.currentTarget.value)} />
            {!details && (
              <div className="src-parsed">
                {[['Server', values.server], ['Freigabe', values.share], ['Unterordner', values.base_path || '–'], ['Port', values.port || 445]].map(([k, v]) => (
                  <span key={String(k)}><span className="mod-label">{String(k)}</span><span className="mono">{String(v || '–')}</span></span>
                ))}
                <button type="button" className="link-button" onClick={() => setDetails(true)}>Einzeln bearbeiten</button>
              </div>
            )}
          </>
        )}
        {details && (
          <div className="admin-form-grid">
            {connection.map((f) => <SettingInput key={f.key} field={f} value={values[f.key]} onChange={(v) => set(f.key, v)} />)}
          </div>
        )}
        {(username || provider.secrets.length > 0) && (
          <div className="src-two">
            {username && <SettingInput field={username} value={values.username} onChange={(v) => set('username', v)} />}
            {provider.secrets.map((s) => (
              <PasswordInput key={s.key} label={s.label} required={s.required && !stored.has(s.key)} autoComplete="new-password"
                error={missingSecret(s.key) ? 'Fehlt. Ohne dies kann Dossra nicht lesen.' : undefined}
                description={stored.has(s.key) ? 'Gespeichert (verschlüsselt). Leer lassen, um es zu behalten.' : (s.help ?? 'Wird verschlüsselt gespeichert.')}
                value={secrets[s.key] ?? ''}
                onChange={(e) => {
                  const v = e.currentTarget.value;
                  setSecrets((old) => ({ ...old, [s.key]: v }));
                }} />
            ))}
          </div>
        )}
        <div className="admin-actions">
          <button type="button" className="open-button" onClick={runCheck} disabled={busy !== null}>
            {busy === 'check' ? 'Teste …' : 'Verbindung testen'}
          </button>
          <span className="mod-muted">prüft Anmeldung und Freigabe, mit den Angaben im Formular</span>
        </div>
        <CheckLine result={check} />
        {status}
      </section>

      <section className="card fx-card src-section" aria-labelledby="src-read">
        <h2 id="src-read" className="fx-title">Lesen</h2>
        <p className="fx-intro">Was Dossra aus dieser Quelle holt.</p>
        <SwitchRow id="src-enabled" label="Aktiv" on={enabled} onChange={setEnabled}
          help="Liest nach Zeitplan. Aus = Dateien bleiben in der Suche, werden aber nicht mehr nachgeführt." />
        <SwitchRow id="src-ocr" label="Gescannte PDFs mit OCR lesen" on={ocr} onChange={setOcr}
          help="Langsamer, findet aber Text in Scans." />
        <SwitchRow id="src-ocr-images" label="Text in Bildern erkennen (OCR)" on={ocrImages} onChange={setOcrImages}
          help="Aus: Fotos werden über ihre Angaben gefunden (Datum, Ort, Kamera, Stichwörter). Ein liest Bilder neu." />
        {exclude && (
          <div className="fx-row">
            <span className="src-indent" />
            <TagsInput style={{ flex: 1 }} label="Nicht lesen" placeholder="Muster + Enter, z. B. *.tmp"
              description="Ordner oder Dateien nach Muster. Systemordner wie #recycle und @eaDir liest Dossra nie."
              value={(values.exclude as string[]) ?? []} onChange={(v) => set('exclude', v)} />
          </div>
        )}
      </section>

      <section className="card fx-card src-section" aria-labelledby="src-who">
        <h2 id="src-who" className="fx-title">Wer sieht was</h2>
        <p className="fx-intro">Wie auf dem NAS. Die genaueste Ordnerregel gilt, sonst die Standardgruppen.</p>
        <TagsInput label="Standardgruppen" data={groups} value={defaultGroups} onChange={setDefaultGroups}
          description="Wer Dateien ohne eigene Ordnerregel sieht. Leer = niemand, * = alle." placeholder="z. B. projekte" />
        {rules}
      </section>

      {openUrl && (
        <section className="card fx-card src-section" aria-labelledby="src-mac">
          <h2 id="src-mac" className="fx-title">Öffnen auf dem Mac</h2>
          <p className="fx-intro">Damit «Im Finder öffnen» auf den Macs im Büro klappt.</p>
          <SettingInput field={{ ...openUrl, label: 'Adresse für den Mac', help: 'z. B. smb://nas/Projekte' }} value={values.open_url}
            onChange={(v) => set('open_url', v)} />
        </section>
      )}

      <div className={`card src-savebar${changes.length || !source ? ' dirty' : ''}`} role="region" aria-label="Speichern">
        {error ? <div role="alert" className="src-save-text err">{error}</div> : (
          <span className="src-save-text">
            {!source ? 'Neue Quelle, noch nicht gespeichert.'
              : changes.length ? `${changes.length} ${changes.length === 1 ? 'Änderung' : 'Änderungen'} nicht gespeichert: ${changes.join(', ')}`
                : 'Alles gespeichert.'}
          </span>
        )}
        {source && changes.length > 0 && <button type="button" className="ghost-button" onClick={discard}>Verwerfen</button>}
        <button type="submit" className="primary-button" disabled={busy !== null || !name.trim() || (source !== undefined && changes.length === 0)}>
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
