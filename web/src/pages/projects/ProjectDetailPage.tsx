/**
 * One project: search inside it, its linked NAS folders, members, norms and open alerts.
 * Project lead and admins change it; everyone who sees it can search in it.
 */
import { Select, TextInput } from '@mantine/core';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { formatDate, formatNumber } from '../../format';
import { NotFoundPage } from '../NotFoundPage';
import {
  deleteProject, getProject, linkNorm, listNorms, listPeople, removeMember, ROLE_LABEL, setMember, STATUS_LABEL, unlinkFolder,
  unlinkNorm, VISIBILITY_LABEL, type MemberRole, type NormOption, type Person, type ProjectDetail,
} from './api';
import { FolderPicker } from './FolderPicker';
import { ProjectSearch } from './ProjectSearch';
import { ProjectTabs } from './ProjectTabs';
import './grundstueck.css';

const ROLE_OPTIONS = Object.entries(ROLE_LABEL).map(([value, label]) => ({ value, label }));

export function ProjectDetailPage() {
  const { id = '' } = useParams();
  const me = useMe();
  const navigate = useNavigate();
  const [p, setP] = useState<ProjectDetail | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [picker, setPicker] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const reload = useCallback(() => {
    getProject(id).then(setP, (e) => {
      // 404 = the project does not exist or is hidden for this person: show "not found", nothing more.
      if (!(e instanceof ApiError && e.status === 404)) setError('Das Projekt konnte nicht geladen werden.');
      setP(null);
    });
  }, [id]);
  useEffect(reload, [reload]);

  /** Run a change, then load the project again. Errors show above the page. */
  const run = (fn: () => Promise<unknown>) => async () => {
    setError(null);
    try {
      await fn();
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das ging nicht. Versuch es gleich nochmals.');
    }
  };

  if (p === undefined) return <div className="label">Lädt …</div>;
  if (p === null) return error ? <div className="notice error">{error}</div> : <NotFoundPage />;

  async function remove() {
    await deleteProject(id);
    navigate('/projekte');
  }

  return (
    <div className="pj">
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div>
          <Link to="/projekte" className="label" style={{ textDecoration: 'none' }}>
            ← Projekte
          </Link>
          <h1 className="schild-title" style={{ margin: '4px 0 0', fontSize: 28 }}>
            <span className="pnr" style={{ fontSize: 20, marginRight: 10 }}>
              {p.number}
            </span>
            {p.name}
            {p.type !== 'allgemein' && (
              <span className="pj-type" title="Projekttyp">
                {p.type_info.label}
              </span>
            )}
          </h1>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <ProjectTabs projectId={p.id} parts={p.type_info.parts} />
          {p.can_edit && (
            <Link to={`/projekte/${p.id}/bearbeiten`} className="open-button">
              Bearbeiten
            </Link>
          )}
          {isAdmin(me) &&
            (confirmDelete ? (
              <>
                <button type="button" className="open-button pj-danger" onClick={run(remove)}>
                  Wirklich löschen
                </button>
                <button type="button" className="chip-add" onClick={() => setConfirmDelete(false)}>
                  Abbrechen
                </button>
              </>
            ) : (
              <button type="button" className="chip-add" onClick={() => setConfirmDelete(true)}>
                Löschen
              </button>
            ))}
        </div>
      </div>

      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}

      {!p.type_info.writable && (
        <div className="warn-note" role="status">
          Modul {p.type_info.label} abgelaufen: Reiter und Daten bleiben lesbar, Abrufen und Ändern sind aus.
        </div>
      )}

      {p.alerts.map((a) => (
        <div key={a.id} className="warn-note">
          <b>{a.title}</b> · {formatDate(a.created)}
          {a.body && <div>{a.body}</div>}
        </div>
      ))}

      <div className="search-body">
        <div className="pj-main">
          <ProjectSearch projectId={p.id} projectNumber={p.number} />
          <Folders p={p} onAdd={() => setPicker(true)} onRemove={(fid) => run(() => unlinkFolder(p.id, fid))()} />
        </div>

        <aside className="aside">
          <div className="schild">
            <div className="schild-head">
              <span className="label">Projekt</span>
              <span className="pnr">{p.number}</span>
            </div>
            <div className="schild-grid">
              <Field label="Status">{STATUS_LABEL[p.status] ?? p.status}</Field>
              <Field label="Phase">{p.phase}</Field>
              <Field label="Gemeinde">{[p.municipality, p.canton].filter(Boolean).join(' ')}</Field>
              {p.type_info.parts.includes('grundstueck') && <Field label="E-GRID">{p.egrid}</Field>}
              <Field label="Sichtbar für">{VISIBILITY_LABEL[p.visibility]}</Field>
              <Field label="Deine Rolle">{p.my_role ? ROLE_LABEL[p.my_role] : isAdmin(me) ? 'Administration' : '–'}</Field>
            </div>
            {(p.address || p.description || p.tags.length > 0) && (
              <div className="schild-body">
                {p.address && <div>{p.address}</div>}
                {p.description && <div style={{ whiteSpace: 'pre-wrap' }}>{p.description}</div>}
                {p.tags.length > 0 && (
                  <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                    {p.tags.map((t) => (
                      <span key={t} className="tag">
                        {t}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
          <Members p={p} run={run} />
          <Norms p={p} run={run} />
        </aside>
      </div>

      {p.can_edit && <FolderPicker projectId={p.id} opened={picker} onClose={() => setPicker(false)} onLinked={reload} />}
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div className="value">{children || '–'}</div>
    </div>
  );
}

function Folders({ p, onAdd, onRemove }: { p: ProjectDetail; onAdd: () => void; onRemove: (folderId: string) => void }) {
  return (
    <section className="card pj-card">
      <div className="pj-card-head">
        <span className="label">Verknüpfte Ordner</span>
        {p.can_edit && (
          <button type="button" className="open-button" onClick={onAdd}>
            Ordner verknüpfen
          </button>
        )}
      </div>
      {p.folders.length === 0 && p.hidden_folders === 0 && (
        <div style={{ fontSize: 14, color: 'var(--d-muted)' }}>
          Noch keine Ordner verknüpft. Ohne Ordner findet die Projektsuche nur Normen.
        </div>
      )}
      {p.folders.length > 0 && (
        <div className="planliste-wrap">
        <table className="planliste">
          <thead>
            <tr>
              <th>Ordner</th>
              <th>Quelle</th>
              <th>Dateien</th>
              {p.can_edit && <th />}
            </tr>
          </thead>
          <tbody>
            {p.folders.map((f) => (
              <tr key={f.id} style={{ cursor: 'default' }}>
                <td className="path" style={{ fontSize: 12, color: 'var(--d-ink)' }}>
                  {f.path}
                </td>
                <td>{f.source}</td>
                <td className="cell-mono">{formatNumber(f.files)}</td>
                {p.can_edit && (
                  <td>
                    <button type="button" className="chip-add" onClick={() => onRemove(f.id)} aria-label={`${f.path} lösen`}>
                      Lösen
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
      {p.hidden_folders > 0 && (
        <div style={{ fontSize: 13, color: 'var(--d-muted)' }}>
          {p.hidden_folders === 1 ? 'Ein weiterer Ordner ist' : `${p.hidden_folders} weitere Ordner sind`} verknüpft, aber für
          dein Konto auf dem NAS gesperrt.
        </div>
      )}
    </section>
  );
}

type Run = (fn: () => Promise<unknown>) => () => Promise<void>;

function Members({ p, run }: { p: ProjectDetail; run: Run }) {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [userId, setUserId] = useState<string | null>(null);
  const [role, setRole] = useState<MemberRole>('mitarbeit');

  useEffect(() => {
    if (p.can_edit) listPeople(p.id).then(setPeople, () => setPeople([]));
  }, [p.id, p.can_edit]);

  const inProject = new Set(p.members.map((m) => m.user_id));
  const candidates = (people ?? []).filter((x) => !inProject.has(x.id)).map((x) => ({ value: x.id, label: x.name || x.email }));

  return (
    <div className="schild">
      <div className="schild-head">
        <span className="label">Mitglieder</span>
        <span className="cell-mono">{p.members.length}</span>
      </div>
      <div className="schild-body">
        {p.members.length === 0 && <div style={{ color: 'var(--d-muted)' }}>Noch niemand eingetragen.</div>}
        {p.members.map((m) => (
          <div key={m.user_id} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <span style={{ flex: 1, minWidth: 0 }}>{m.name || m.email}</span>
            {p.can_edit ? (
              <>
                <Select size="xs" w={140} data={ROLE_OPTIONS} value={m.role} allowDeselect={false} aria-label={`Rolle von ${m.name}`}
                  onChange={(v) => v && run(() => setMember(p.id, m.user_id, v as MemberRole))()} />
                <button type="button" className="chip-add" aria-label={`${m.name} entfernen`}
                  onClick={run(() => removeMember(p.id, m.user_id))}>
                  ×
                </button>
              </>
            ) : (
              <span className="cell-mono">{ROLE_LABEL[m.role]}</span>
            )}
          </div>
        ))}
        {p.can_edit && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, borderTop: '1px solid var(--pj-line-soft)', paddingTop: 8 }}>
            <Select size="xs" placeholder="Person hinzufügen" data={candidates} value={userId} searchable
              aria-label="Person" onChange={setUserId} />
            <div style={{ display: 'flex', gap: 8 }}>
              <Select size="xs" style={{ flex: 1 }} data={ROLE_OPTIONS} value={role} allowDeselect={false} aria-label="Rolle"
                onChange={(v) => v && setRole(v as MemberRole)} />
              <button type="button" className="open-button" style={{ height: 30 }} disabled={!userId}
                onClick={run(async () => {
                  if (userId) await setMember(p.id, userId, role);
                  setUserId(null);
                })}>
                Hinzufügen
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function Norms({ p, run }: { p: ProjectDetail; run: Run }) {
  const [norms, setNorms] = useState<NormOption[] | null>(null);
  const [normId, setNormId] = useState<string | null>(null);
  const [note, setNote] = useState('');

  useEffect(() => {
    if (p.can_edit) listNorms().then(setNorms, () => setNorms([]));
  }, [p.can_edit]);

  const linked = new Set(p.norms.map((n) => n.id));
  const options = (norms ?? []).filter((n) => !linked.has(n.id))
    .map((n) => ({ value: n.id, label: `${n.code}:${n.edition} ${n.title}` }));

  return (
    <div className="schild">
      <div className="schild-head">
        <span className="label">Normen im Projekt</span>
        <span className="cell-mono">{p.norms.length}</span>
      </div>
      <div className="schild-body">
        {p.norms.length === 0 && <div style={{ color: 'var(--d-muted)' }}>Keine Normen verknüpft.</div>}
        {p.norms.map((n) => (
          <div key={n.id} style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <Link to={`/normen/${n.id}`} className="norm-code" style={{ fontSize: 14, textDecoration: 'none' }}>
                {n.code}:{n.edition}
              </Link>{' '}
              {n.status !== 'gültig' && <span className="ext">{n.status}</span>}
              <div>{n.title}</div>
              {n.note && <div style={{ color: 'var(--d-muted)' }}>{n.note}</div>}
            </div>
            {p.can_edit && (
              <button type="button" className="chip-add" aria-label={`${n.code} lösen`} onClick={run(() => unlinkNorm(p.id, n.id))}>
                ×
              </button>
            )}
          </div>
        ))}
        {p.can_edit && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, borderTop: '1px solid var(--pj-line-soft)', paddingTop: 8 }}>
            <Select size="xs" placeholder="Norm aus dem Register" data={options} value={normId} searchable aria-label="Norm"
              onChange={setNormId} />
            <TextInput size="xs" placeholder="Notiz des Büros (optional)" value={note} aria-label="Notiz"
              onChange={(e) => setNote(e.currentTarget.value)} />
            <button type="button" className="open-button" style={{ height: 30, alignSelf: 'flex-start' }} disabled={!normId}
              onClick={run(async () => {
                if (normId) await linkNorm(p.id, normId, note.trim() || null);
                setNormId(null);
                setNote('');
              })}>
              Norm verknüpfen
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
