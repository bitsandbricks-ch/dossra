/**
 * Create a project (admins) or change one (project lead, admins). Only admins change who sees it.
 * Without :id in the path this is the create form.
 *
 * Projekttyp (board "Idee 22"): the picker offers only types whose module is licensed (active, trial, grace) plus
 * Allgemein. With only one such type it is not shown. Address, Gemeinde and E-GRID belong to the Grundstück part and
 * show only for types that have it; values already stored stay when the type changes.
 */
import { Radio, Select, Stack, TagsInput, Textarea, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { NotFoundPage } from '../NotFoundPage';
import {
  createProject, getProject, projectTypes, STATUS_LABEL, updateProject, VISIBILITY_LABEL, type ProjectInput, type ProjectTypes,
} from './api';

const EMPTY: ProjectInput = {
  number: '', name: '', type: null, phase: null, status: 'aktiv', address: null, municipality: null, canton: null,
  egrid: null, tags: [], visibility: 'buero', description: null,
};

/** SIA 112 phases, as the office names them. Free text is allowed too. */
const PHASES = ['Strategische Planung', 'Vorstudien', 'Projektierung', 'Ausschreibung', 'Realisierung', 'Bewirtschaftung'];

const options = (labels: Record<string, string>) => Object.entries(labels).map(([value, label]) => ({ value, label }));

/** Empty text -> null, so the server stores "no value" and not "". */
const orNull = (s: string | null) => (s && s.trim() ? s.trim() : null);

export function ProjectFormPage() {
  const { id } = useParams();
  const me = useMe();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  // "Neues Projekt hier" on Grundstücke passes the parcel along: ?adresse=&gemeinde=&kanton=&egrid=
  const [form, setForm] = useState<ProjectInput>(() => (id ? EMPTY : {
    ...EMPTY, address: params.get('adresse'), municipality: params.get('gemeinde'), canton: params.get('kanton'),
    egrid: params.get('egrid'),
  }));
  const [state, setState] = useState<'loading' | 'ready' | 'missing'>(id ? 'loading' : 'ready');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [types, setTypes] = useState<ProjectTypes | null>(null);
  const [savedType, setSavedType] = useState<string | null>(null);

  useEffect(() => {
    projectTypes().then(
      (t) => {
        setTypes(t);
        if (!id) setForm((f) => ({ ...f, type: f.type ?? t.default }));
      },
      () => setTypes({ types: [], default: 'allgemein' }),
    );
  }, [id]);

  useEffect(() => {
    if (!id) return;
    getProject(id).then(
      (p) => {
        if (!p.can_edit) return setState('missing');
        const { number, name, type, phase, status, address, municipality, canton, egrid, tags, visibility, description } = p;
        setForm({ number, name, type, phase, status, address, municipality, canton, egrid, tags, visibility, description });
        setSavedType(type);
        setState('ready');
      },
      () => setState('missing'),
    );
  }, [id]);

  if (!id && !isAdmin(me)) return <NotFoundPage />;
  if (state === 'missing') return <NotFoundPage />;
  if (state === 'loading') return <div className="label">Lädt …</div>;

  // Types to offer: the ones that may be picked now, plus the project's own type when its module has ended.
  const offered = (types?.types ?? []).filter((t) => t.selectable || t.id === savedType);
  const current = types?.types.find((t) => t.id === form.type);
  const showParcel = !types || !current || current.parts.includes('grundstueck');

  const set = <K extends keyof ProjectInput>(key: K, value: ProjectInput[K]) => setForm((f) => ({ ...f, [key]: value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: ProjectInput = {
      ...form, number: form.number.trim(), name: form.name.trim(), phase: orNull(form.phase), address: orNull(form.address),
      municipality: orNull(form.municipality), canton: orNull(form.canton)?.toUpperCase() ?? null, egrid: orNull(form.egrid),
      description: orNull(form.description),
    };
    try {
      if (id) {
        const { number: _number, visibility, ...rest } = body;
        await updateProject(id, isAdmin(me) ? { ...rest, visibility } : rest);
        navigate(`/projekte/${id}`);
      } else {
        const created = await createProject(body);
        navigate(`/projekte/${created.id}`);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Speichern ging nicht. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="pj">
    <form onSubmit={submit} noValidate className="card pj-card" style={{ maxWidth: 760, gap: 16, padding: 28 }}>
      <div>
        <span className="label">{id ? 'Projekt bearbeiten' : 'Neues Projekt'}</span>
        <h1 className="schild-title" style={{ margin: '4px 0 0' }}>
          {id ? `${form.number} ${form.name}` : 'Projekt anlegen'}
        </h1>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '160px 1fr', gap: 16 }}>
        <TextInput label="Nummer" required value={form.number} disabled={!!id} maxLength={40} placeholder="2401"
          onChange={(e) => set('number', e.currentTarget.value)} />
        <TextInput label="Name" required value={form.name} maxLength={300} onChange={(e) => set('name', e.currentTarget.value)} />
      </div>
      {offered.length > 1 && (
        <Radio.Group label="Projekttyp" value={form.type ?? ''} onChange={(v) => set('type', v as ProjectInput['type'])}
          description="Der Typ bestimmt die Reiter, zum Beispiel Grundstück. Wechseln blendet Reiter nur aus, die Daten bleiben.">
          <Stack gap={8} mt={8}>
            {offered.map((t) => (
              <Radio key={t.id} value={t.id} disabled={!t.selectable && t.id !== form.type}
                label={t.state_label && t.state !== 'active' ? `${t.label} · ${t.state_label}` : t.label}
                description={t.selectable ? t.hint : `${t.hint}. Modul abgelaufen: nur lesen, für neue Projekte nicht wählbar.`} />
            ))}
          </Stack>
          {isAdmin(me) && (
            <div style={{ fontSize: 12, color: 'var(--d-muted)', marginTop: 8 }}>
              Nur Typen aus lizenzierten Modulen. Weitere unter <Link to="/admin/lizenz">System › Module und Lizenz</Link>.
            </div>
          )}
        </Radio.Group>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <Select label="Phase" data={PHASES} value={form.phase} searchable clearable
          onChange={(v) => set('phase', v)} />
        <Select label="Status" data={options(STATUS_LABEL)} value={form.status} allowDeselect={false}
          onChange={(v) => v && set('status', v as ProjectInput['status'])} />
      </div>
      {showParcel && (
      <>
      <TextInput label="Adresse" value={form.address ?? ''} onChange={(e) => set('address', e.currentTarget.value)} />
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 100px 1fr', gap: 16 }}>
        <TextInput label="Gemeinde" value={form.municipality ?? ''} onChange={(e) => set('municipality', e.currentTarget.value)} />
        <TextInput label="Kanton" value={form.canton ?? ''} maxLength={2} placeholder="SZ"
          onChange={(e) => set('canton', e.currentTarget.value)} />
        <TextInput label="E-GRID" value={form.egrid ?? ''} placeholder="CH…" onChange={(e) => set('egrid', e.currentTarget.value)} />
      </div>
      </>
      )}
      <TagsInput label="Stichworte" value={form.tags} onChange={(v) => set('tags', v)} placeholder="Holzbau, Minergie-P …" />
      <Textarea label="Beschreibung" autosize minRows={3} value={form.description ?? ''}
        onChange={(e) => set('description', e.currentTarget.value)} />
      <Select label="Wer sieht das Projekt?" data={options(VISIBILITY_LABEL)} value={form.visibility} allowDeselect={false}
        disabled={!isAdmin(me)}
        description="Dateien bleiben in jedem Fall durch die NAS-Rechte geschützt. «Nur Mitglieder» blendet das Projekt und seine Dateien für alle anderen aus."
        onChange={(v) => v && set('visibility', v as ProjectInput['visibility'])} />
      {error && (
        <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>
          {error}
        </div>
      )}
      <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
        <button type="submit" className="primary-button" disabled={busy || !form.number.trim() || !form.name.trim()}>
          {busy ? 'Speichern …' : 'Speichern'}
        </button>
        <Link to={id ? `/projekte/${id}` : '/projekte'}>Abbrechen</Link>
      </div>
    </form>
    </div>
  );
}
