/**
 * /admin/ausschluesse: rules that keep files out of search (spec board "Idee 21"). A rule names a folder, a file name
 * pattern, file types or one file, and hides them always or only when a search contains certain words. Rules only
 * hide: the files stay on the NAS and in the index, and NAS rights decide as before. Server: modules/exclusions.py.
 *
 * The search page's right-click menu opens this page with ?neu=datei&muster=…&woerter=… to start a rule for one file.
 */
import { Modal, Radio, SegmentedControl, Select, TagsInput, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { formatNumber } from '../../format';
import {
  createExclusion, deleteExclusion, listExclusions, listSources, previewExclusion, updateExclusion,
  type Exclusion, type ExclusionInput, type ExclusionKind,
} from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';

export const KIND_LABEL: Record<ExclusionKind, string> = { ordner: 'Ordner', name: 'Dateiname', typ: 'Dateityp', datei: 'Datei' };

const FIELD: Record<ExclusionKind, { label: string; placeholder: string; help: string }> = {
  ordner: { label: 'Ordner', placeholder: '99_Archiv/Wettbewerbe', help: 'Pfad in der Quelle, mit allen Unterordnern.' },
  name: { label: 'Dateiname', placeholder: '*_alt.*', help: '* steht für beliebig viele Zeichen, ? für eines. Gross/klein egal.' },
  typ: { label: 'Dateiendungen', placeholder: 'bak tmp dwl', help: 'Eine oder mehrere, mit Leerschlag getrennt.' },
  datei: { label: 'Datei', placeholder: 'Vorlagen/Leistungsbeschrieb.docx', help: 'Pfad der Datei in der Quelle.' },
};

const KINDS = Object.keys(KIND_LABEL) as ExclusionKind[];
const isKind = (v: string | null): v is ExclusionKind => v !== null && (KINDS as string[]).includes(v);

export function ExclusionsPage() {
  const rules = useLoad(listExclusions);
  const sources = useLoad(listSources);
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState<Exclusion | ExclusionInput | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Started from a search result: open the dialog filled in, then drop the address values.
  useEffect(() => {
    const kind = params.get('neu');
    if (!isKind(kind)) return;
    const words = params.getAll('wort');
    setEditing({ kind, pattern: params.get('muster') ?? '', source: null, words, enabled: true });
    setParams({}, { replace: true });
  }, [params, setParams]);

  const sourceName = (id: string | null) => (id ? sources.data?.find((x) => x.id === id)?.name ?? 'Quelle' : 'Alle Quellen');

  async function toggle(r: Exclusion) {
    try {
      await updateExclusion(r.id, { enabled: !r.enabled });
      rules.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <>
      <AdminTabs />
      <ErrorBox message={rules.error ?? error} />
      <div className="admin-actions" style={{ justifyContent: 'space-between' }}>
        <div className="admin-intro">
          Nimm Dateien von der Suche aus: immer, oder nur wenn jemand nach bestimmten Wörtern sucht. Die Regeln gelten für
          alle im Büro.
        </div>
        <button type="button" className="primary-button"
          onClick={() => setEditing({ kind: 'ordner', pattern: '', source: null, words: [], enabled: true })}>
          + Regel
        </button>
      </div>
      {!rules.data && !rules.error && <Loading />}
      {rules.data && (
        <div className="planliste-wrap">
          <table className="planliste exclusions">
            <thead>
              <tr><th>Was</th><th>Muster</th><th>Quelle</th><th>Wann ausblenden</th><th style={{ textAlign: 'right' }}>Dateien</th><th>Aktiv</th></tr>
            </thead>
            <tbody>
              {rules.data.rules.map((r) => (
                <tr key={r.id} onClick={() => setEditing(r)} className={r.enabled ? '' : 'off'}>
                  <td><span className="ext" style={{ marginLeft: 0, textTransform: 'none' }}>{KIND_LABEL[r.kind]}</span></td>
                  <td className="cell-mono" style={{ whiteSpace: 'normal', wordBreak: 'break-all' }}>
                    {r.kind === 'typ' ? r.pattern.split(' ').map((e) => `.${e}`).join(' ') : r.pattern}
                  </td>
                  <td>{sourceName(r.source)}</td>
                  <td>
                    {r.words.length === 0 ? 'Nie in der Suche' : (
                      <span className="exclusion-words">
                        <span style={{ color: 'var(--d-muted)' }}>nur bei</span>
                        {r.words.map((w) => <span key={w} className="chip on">{w}</span>)}
                      </span>
                    )}
                  </td>
                  <td className="cell-mono" style={{ textAlign: 'right' }}>{formatNumber(r.files)}</td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <button type="button" role="switch" aria-checked={r.enabled} className="fx-switch" onClick={() => toggle(r)}
                      aria-label={`Regel ${r.pattern} ${r.enabled ? 'ausschalten' : 'einschalten'}`}>
                      <span className="knob" />
                    </button>
                  </td>
                </tr>
              ))}
              {rules.data.rules.length === 0 && (
                <tr><td colSpan={6} style={{ color: 'var(--d-muted)' }}>Noch keine Regeln. Die Suche zeigt alle Dateien, die du sehen darfst.</td></tr>
              )}
            </tbody>
          </table>
          <div className="list-foot">
            Regeln blenden nur aus. Die Dateien bleiben auf dem NAS und im Index, und eine Regel wirkt sofort, ohne neues
            Einlesen. Was die NAS-Rechte verbergen, bleibt verborgen. Normen sind nie betroffen.
          </div>
        </div>
      )}
      <Modal radius="lg" opened={editing !== null} onClose={() => setEditing(null)} centered size="lg"
        title={editing && 'id' in editing ? 'Regel bearbeiten' : 'Neue Regel'}>
        {editing && (
          <RuleForm rule={editing} sources={(sources.data ?? []).map((x) => ({ value: x.id, label: x.name }))}
            onDone={() => {
              setEditing(null);
              rules.reload();
            }} />
        )}
      </Modal>
    </>
  );
}

function RuleForm({ rule, sources, onDone }: {
  rule: Exclusion | ExclusionInput;
  sources: { value: string; label: string }[];
  onDone: () => void;
}) {
  const [kind, setKind] = useState<ExclusionKind>(rule.kind);
  const [pattern, setPattern] = useState(rule.pattern);
  const [source, setSource] = useState<string | null>(rule.source);
  const [onlyWords, setOnlyWords] = useState(rule.words.length > 0);
  const [words, setWords] = useState<string[]>(rule.words);
  const [preview, setPreview] = useState<Exclusion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const input: ExclusionInput = { kind, pattern, source, words: onlyWords ? words : [], enabled: rule.enabled };

  // How many files the rule covers, while typing (a short pause first).
  const key = JSON.stringify([kind, pattern, source]);
  useEffect(() => {
    if (!pattern.trim()) {
      setPreview(null);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      previewExclusion(input).then((p) => live && setPreview(p), () => live && setPreview(null));
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if ('id' in rule) await updateExclusion(rule.id, input);
      else await createExclusion(input);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!('id' in rule)) return;
    setBusy(true);
    try {
      await deleteExclusion(rule.id);
      onDone();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  const field = FIELD[kind];
  return (
    <form onSubmit={submit} noValidate style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div>
        <div className="exclusion-label">Was ausnehmen</div>
        <SegmentedControl value={kind} onChange={(v) => setKind(v as ExclusionKind)}
          data={KINDS.map((k) => ({ value: k, label: KIND_LABEL[k] }))} />
      </div>
      <TextInput label={field.label} placeholder={field.placeholder} description={field.help} value={pattern}
        onChange={(e) => setPattern(e.currentTarget.value)} styles={{ input: { fontFamily: 'var(--bnb-font-mono)' } }} />
      <Select label="Quelle" value={source ?? ''} onChange={(v) => setSource(v || null)} allowDeselect={false}
        data={[{ value: '', label: 'Alle Quellen' }, ...sources]} />
      <Radio.Group label="Wann ausblenden" value={onlyWords ? 'woerter' : 'immer'} onChange={(v) => setOnlyWords(v === 'woerter')}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 6 }}>
          <Radio value="immer" label="Immer: nie in der Suche zeigen" />
          <Radio value="woerter" label="Nur wenn jemand nach diesen Wörtern sucht" />
        </div>
      </Radio.Group>
      {onlyWords && (
        <TagsInput aria-label="Suchwörter" placeholder="Wort hinzufügen" value={words} onChange={setWords}
          description="Auch andere Wortformen: «Offerten» zählt wie «Offerte»." style={{ marginLeft: 24 }} />
      )}
      {preview && (
        <div className="exclusion-preview" role="status">
          <b>Betrifft {formatNumber(preview.files)} {preview.files === 1 ? 'Datei' : 'Dateien'}</b>
          {preview.examples.length > 0 && <>, zum Beispiel
            <div className="cell-mono exclusion-examples">{preview.examples.map((x) => <div key={x}>{x}</div>)}</div>
          </>}
        </div>
      )}
      {error && <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>{error}</div>}
      <div className="admin-actions">
        {'id' in rule && <button type="button" className="outline-button" onClick={remove} disabled={busy}>Löschen</button>}
        <span style={{ flex: 1 }} />
        <button type="submit" className="primary-button" disabled={busy || !pattern.trim() || (onlyWords && words.length === 0)}>
          {busy ? 'Speichert …' : 'Speichern'}
        </button>
      </div>
    </form>
  );
}
