/**
 * /normen/:id: all about one Grundlagen entry ("Alle Angaben" in the Grundlagen panel). The Planschild on the right
 * holds number, edition, status and the link to the publisher's viewer; the left side shows the full text and its
 * sources (index state, public link, uploaded copy, NAS file or folder, licence note), the files that cite it, the
 * office's section notes, the projects that work to this edition and its open alerts. Admins can edit, switch the
 * full text, give the office's own copy, register a new edition, and delete.
 */
import { useConfirm } from '@bitsandbricks/ui';
import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { formatDate } from '../../format';
import { NotFoundPage } from '../NotFoundPage';
import { AnswerLinks, useAnswersCiting } from '../chat/AnswerLinks';
import { kindLabel, listAlerts, listWatches, type Alert, type Watch } from '../alerts/api';
import { deleteNorm, getGrundlage, getNorm, normLabel, updateNorm, type GrundlageDetail, type NormDetail } from './api';
import { citeHref, OwnCopy, PackTag, TextSwitch, TextTag, textLine } from './GrundlagenPage';
import { FullText } from './FullText';
import { NewEditionModal } from './EditionAndImport';
import { NormForm } from './NormForm';
import { NormStatus, RegisterNotice, UNVERIFIED_TEXT } from './NormStatus';

export function NormDetailPage() {
  const { id = '' } = useParams();
  const admin = isAdmin(useMe());
  const navigate = useNavigate();
  const confirm = useConfirm();
  const [norm, setNorm] = useState<NormDetail | null>(null);
  const [g, setG] = useState<GrundlageDetail | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [watches, setWatches] = useState<Watch[]>([]);
  const answers = useAnswersCiting('norm', id);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [editionOpen, setEditionOpen] = useState(false);

  const load = useCallback(() => {
    getNorm(id).then(
      (n) => {
        setNorm(n);
        setError(null);
      },
      (e: Error) => (e instanceof ApiError && (e.status === 404 || e.status === 422) ? setMissing(true) : setError(e.message)),
    );
    getGrundlage(id).then(setG, () => setG(null));
    listAlerts({ normId: id }).then(setAlerts, () => setAlerts([]));
    listWatches().then((w) => setWatches(w.filter((x) => x.norm_id === id)), () => setWatches([]));
  }, [id]);

  useEffect(() => {
    setNorm(null);
    setMissing(false);
    load();
  }, [load]);

  if (missing) return <NotFoundPage />;
  if (error && !norm) {
    return (
      <div className="notice error" role="alert">
        {error}
      </div>
    );
  }
  if (!norm) return null;

  async function remove() {
    if (!norm) return;
    const ok = await confirm({
      title: `${normLabel(norm)} aus dem Register löschen?`,
      body: 'Verknüpfungen zu Projekten und Meldungen zu dieser Ausgabe werden mitgelöscht.',
      confirmLabel: 'Löschen',
    });
    if (!ok) return;
    try {
      await deleteNorm(norm.id);
      navigate('/grundlagen');
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function markVerified() {
    if (!norm) return;
    try {
      await updateNorm(norm.id, { verified: true });
      load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const replacedBy = norm.replaced_by_id ? (norm.editions ?? []).find((e) => e.id === norm.replaced_by_id) : undefined;

  return (
    <div className="reg">
      <div>
        <Link to="/grundlagen" className="label" style={{ textDecoration: 'none' }}>
          ← Grundlagen
        </Link>
      </div>
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      <div className="search-body">
        <div style={{ flex: '999 1 520px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 24 }}>
          <div>
            <div className="norm-code" style={{ fontSize: 22 }}>
              {normLabel(norm)}
            </div>
            <h1 style={{ margin: '2px 0 0', fontSize: 30, fontWeight: 600, letterSpacing: '-0.02em', lineHeight: 1.2 }}>{norm.title}</h1>
          </div>
          {replacedBy && (
            <div className="warn-note">
              <b>Ersetzt</b> durch <Link to={`/normen/${replacedBy.id}`}>{norm.code}:{replacedBy.edition}</Link>. Prüfe, welche
              Ausgabe für ein Projekt massgebend ist (z. B. Stand der Baueingabe).
            </div>
          )}
          {!norm.verified && (
            <div className="warn-note">
              <b>{UNVERIFIED_TEXT.split(':')[0]}:</b>
              {UNVERIFIED_TEXT.slice(UNVERIFIED_TEXT.indexOf(':') + 1)}
            </div>
          )}
          <RegisterNotice text={g?.text ?? norm.text} />

          {g && g.id === norm.id && <SourcesCard g={g} admin={admin} onChanged={load} />}

          {g && g.id === norm.id && (g.document_url || g.file_id || (g.text === 'index' && g.text_pages > 0)) && <FullText g={g} />}

          {g && g.id === norm.id && (
            <section className="card">
              <span className="label">
                In deinen Dateien zitiert{(g.cited?.count ?? 0) ? ` (${(g.cited?.count ?? 0)})` : ''}
              </span>
              {(g.cited?.files ?? []).length === 0 ? (
                <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>Nicht gefunden: keine deiner Dateien nennt {norm.code}.</div>
              ) : (
                <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                  {(g.cited?.files ?? []).map((f) => (
                    <li key={f.id}>
                      <Link to={citeHref(f.id, norm.code, f.page)}>{f.name}</Link>
                      {f.where && <span style={{ color: 'var(--d-faint)', fontSize: 12 }}> · {f.where}</span>}
                    </li>
                  ))}
                </ul>
              )}
              {(g.cited?.count ?? 0) > (g.cited?.files ?? []).length && (
                <Link to={`/?q=${encodeURIComponent(`"${norm.code}"`)}`} style={{ fontSize: 14 }}>Alle in der Suche</Link>
              )}
            </section>
          )}

          {answers.length > 0 && (
            <section className="card" aria-label="KI-Antworten mit dieser Grundlage">
              <span className="label">KI-Antworten mit dieser Grundlage</span>
              <AnswerLinks key={id} answers={answers} />
            </section>
          )}

          <section className="card">
            <span className="label">Ziffern und Notizen des Büros</span>
            {(norm.sections ?? []).length === 0 ? (
              <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>Noch keine Ziffern erfasst.</div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="planliste">
                  <thead>
                    <tr>
                      <th>Ziffer</th>
                      <th>Stichwort</th>
                      <th>Eigene Notiz</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(norm.sections ?? []).map((s, i) => (
                      <tr key={i} style={{ cursor: 'default' }}>
                        <td className="cell-mono">{s.ziffer}</td>
                        <td>{s.titel}</td>
                        <td>{s.notiz}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card">
            <span className="label">Projekte mit dieser Ausgabe</span>
            {(norm.projects ?? []).length === 0 ? (
              <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>Kein sichtbares Projekt arbeitet mit dieser Ausgabe.</div>
            ) : (
              <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                {(norm.projects ?? []).map((p) => (
                  <li key={p.id}>
                    <Link to={`/projekte/${p.id}`}>
                      <span className="pnr">{p.number}</span> {p.name}
                    </Link>{' '}
                    <span style={{ color: 'var(--d-faint)', fontSize: 12 }}>{p.status}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {alerts.length > 0 && (
            <section className="card">
              <span className="label">Offene Meldungen</span>
              <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                {alerts.map((a) => (
                  <li key={a.id}>
                    <span className="cell-mono">{formatDate(a.created)}</span> · {kindLabel(a.kind)}: {a.title}
                  </li>
                ))}
              </ul>
              <Link to="/meldungen" style={{ fontSize: 14 }}>
                Zu den Meldungen
              </Link>
            </section>
          )}
        </div>

        <aside className="aside">
          <div className="schild">
            <div className="schild-head">
              <span className="label">Normenregister</span>
              <NormStatus status={norm.status} />
            </div>
            <div className="schild-grid">
              <div>
                <div className="label">Nummer</div>
                <div className="value mono">{norm.code}</div>
              </div>
              <div>
                <div className="label">Ausgabe</div>
                <div className="value mono">{norm.edition}</div>
              </div>
              <div>
                <div className="label">Herausgeber</div>
                <div className="value">{norm.publisher}</div>
              </div>
              <div>
                <div className="label">Gilt ab</div>
                <div className="value mono">{formatDate(norm.valid_from) || '–'}</div>
              </div>
              <div>
                <div className="label">Geprüft</div>
                <div className="value">{norm.verified ? 'ja' : 'noch offen'}</div>
              </div>
              <div>
                <div className="label">Geändert</div>
                <div className="value mono">{formatDate(norm.updated) || '–'}</div>
              </div>
            </div>
            <div className="schild-body">
              {(norm.topics ?? []).length > 0 && (
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                  {(norm.topics ?? []).map((t) => (
                    <span key={t} className="tag">
                      {t}
                    </span>
                  ))}
                </div>
              )}
              {(norm.keywords ?? []).length > 0 && <div style={{ color: 'var(--d-muted)' }}>Stichwörter: {(norm.keywords ?? []).join(', ')}</div>}
              {norm.office_note && <div style={{ whiteSpace: 'pre-wrap' }}>{norm.office_note}</div>}
              {norm.viewer_url ? (
                <a className="open-button" href={norm.viewer_url} target="_blank" rel="noreferrer noopener" style={{ alignSelf: 'flex-start' }}>
                  Im Viewer öffnen ↗
                </a>
              ) : (
                <div style={{ color: 'var(--d-faint)' }}>Kein Link zum Viewer erfasst.</div>
              )}
            </div>
          </div>

          {(norm.editions ?? []).length > 1 && (
            <div className="card">
              <span className="label">Ausgaben</span>
              <ul style={{ margin: '4px 0 0', paddingLeft: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 4 }}>
                {(norm.editions ?? []).map((e) => (
                  <li key={e.id} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    {e.id === norm.id ? (
                      <span className="mono" style={{ fontWeight: 600 }}>
                        {norm.code}:{e.edition}
                      </span>
                    ) : (
                      <Link to={`/normen/${e.id}`} className="mono">
                        {norm.code}:{e.edition}
                      </Link>
                    )}
                    <NormStatus status={e.status} />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {watches.length === 0 && (
            <div className="card">
              <span className="label">Beobachtete Seiten</span>
              <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>
                Keine. Änderungen verfolgen lässt sich im Bereich Grundlagen oder unter Meldungen › Seiten.
              </div>
            </div>
          )}
          {watches.length > 0 && (
            <div className="card">
              <span className="label">Beobachtete Seiten</span>
              <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>
                {watches.map((w) => (
                  <li key={w.id}>
                    <a href={w.url} target="_blank" rel="noreferrer noopener">
                      {w.name}
                    </a>
                    {!w.enabled && <span style={{ color: 'var(--d-faint)' }}> (pausiert)</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {admin && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="primary-button" onClick={() => setEditOpen(true)}>
                Bearbeiten
              </button>
              {norm.status !== 'ersetzt' && (
                <button type="button" className="soft-button" onClick={() => setEditionOpen(true)}>
                  Neue Ausgabe
                </button>
              )}
              {!norm.verified && (
                <button type="button" className="soft-button" onClick={() => void markVerified()}>
                  Als geprüft markieren
                </button>
              )}
              <button type="button" className="soft-button danger" onClick={() => void remove()}>
                Löschen
              </button>
            </div>
          )}
        </aside>
      </div>

      <NormForm norm={norm} opened={editOpen} onClose={() => setEditOpen(false)}
        onSaved={() => {
          setEditOpen(false);
          load();
        }} />
      <NewEditionModal norm={norm} opened={editionOpen} onClose={() => setEditionOpen(false)}
        onSaved={(n) => {
          setEditionOpen(false);
          navigate(`/normen/${n.id}`);
        }} />
    </div>
  );
}


/** Full text and where it comes from: index state, public link, uploaded copy, NAS file or folder, licence. */
function SourcesCard({ g, admin, onChanged }: { g: GrundlageDetail; admin: boolean; onChanged: () => void }) {
  const line = textLine(g);
  const nas = g.file_id
    ? <Link to={`/dateien/${g.file_id}`}>{g.file_path}</Link>
    : g.folder
      ? <Link to={`/?q=*&quelle=${g.folder.source_id}&ordner=${encodeURIComponent(g.folder.path)}`}>{g.file_path}/ ({g.folder.files} Dateien)</Link>
      : <span>{g.file_path} <span style={{ color: 'var(--d-faint)' }}>(nicht im Index oder für dich nicht sichtbar)</span></span>;
  return (
    <section className="card">
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <span className="label" style={{ marginRight: 'auto' }}>Volltext und Quellen</span>
        <PackTag pack={g.pack} />
        <TextTag text={g.text} />
      </div>
      <dl className="gl-sources">
        {line && <><dt>Im Index</dt><dd>{line}</dd></>}
        {g.full_text_url && (
          <><dt>Volltext-Link</dt><dd><a href={g.full_text_url} target="_blank" rel="noreferrer noopener">{g.full_text_url}</a></dd></>
        )}
        {g.upload_name && (
          <><dt>Eigene Kopie</dt><dd>{g.upload_url ? <a href={g.upload_url} target="_blank" rel="noreferrer">{g.upload_name}</a> : g.upload_name}</dd></>
        )}
        {g.file_path && <><dt>NAS</dt><dd>{nas}</dd></>}
        {g.viewer_url && (
          <><dt>Viewer</dt><dd><a href={g.viewer_url} target="_blank" rel="noreferrer noopener">{g.viewer_url}</a></dd></>
        )}
        {g.licence_note && <><dt>Lizenz und Quelle</dt><dd>{g.licence_note}</dd></>}
        {g.deadline && <><dt>Frist</dt><dd>{formatDate(g.deadline)}</dd></>}
        {!g.full_text_url && !g.upload_name && !g.file_path && !g.viewer_url && (
          <><dt>Quelle</dt><dd style={{ color: 'var(--d-muted)' }}>Kein Link und keine Datei erfasst.</dd></>
        )}
      </dl>
      {(g.text_files ?? []).length > 0 && (
        <div>
          <span className="label">Gelesene Dateien</span>
          <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>
            {(g.text_files ?? []).map((f) => (
              <li key={f.id}>
                <Link to={`/dateien/${f.id}`}>{f.path}</Link>{' '}
                <span style={{ color: 'var(--d-faint)', fontSize: 12 }}>{f.pages} {f.pages === 1 ? 'Seite' : 'Seiten'}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {g.paid && (
        <div style={{ color: 'var(--d-faint)', fontSize: 12 }}>
          Bezahlte Norm: Volltext nur aus der eigenen Kopie des Büros, der Text bleibt im Büro.
        </div>
      )}
      {admin && (
        <>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}><TextSwitch d={g} onChanged={onChanged} /></div>
          <OwnCopy d={g} onChanged={onChanged} />
        </>
      )}
    </section>
  );
}
