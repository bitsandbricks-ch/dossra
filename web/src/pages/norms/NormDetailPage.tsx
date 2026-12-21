/**
 * /normen/:id: one register entry. The Planschild on the right holds number, edition, status and the link to the
 * publisher's viewer; the left side lists the office's section notes, the other editions, the projects that work
 * to this edition and its open alerts. Admins can edit, register a new edition, and delete.
 */
import { useConfirm } from '@bitsandbricks/ui';
import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ApiError } from '../../api';
import { isAdmin, useMe } from '../../auth';
import { formatDate } from '../../format';
import { NotFoundPage } from '../NotFoundPage';
import { kindLabel, listAlerts, listWatches, type Alert, type Watch } from '../alerts/api';
import { deleteNorm, getNorm, normLabel, updateNorm, type NormDetail } from './api';
import { NewEditionModal } from './EditionAndImport';
import { NormForm } from './NormForm';
import { NormStatus, RegisterNotice, UNVERIFIED_TEXT } from './NormStatus';

export function NormDetailPage() {
  const { id = '' } = useParams();
  const admin = isAdmin(useMe());
  const navigate = useNavigate();
  const confirm = useConfirm();
  const [norm, setNorm] = useState<NormDetail | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [watches, setWatches] = useState<Watch[]>([]);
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

  const replacedBy = norm.replaced_by_id ? norm.editions.find((e) => e.id === norm.replaced_by_id) : undefined;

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
          <RegisterNotice />

          <section className="card">
            <span className="label">Ziffern und Notizen des Büros</span>
            {norm.sections.length === 0 ? (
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
                    {norm.sections.map((s, i) => (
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
            {norm.projects.length === 0 ? (
              <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>Kein sichtbares Projekt arbeitet mit dieser Ausgabe.</div>
            ) : (
              <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                {norm.projects.map((p) => (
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
              {norm.topics.length > 0 && (
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                  {norm.topics.map((t) => (
                    <span key={t} className="tag">
                      {t}
                    </span>
                  ))}
                </div>
              )}
              {norm.keywords.length > 0 && <div style={{ color: 'var(--d-muted)' }}>Stichwörter: {norm.keywords.join(', ')}</div>}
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

          {norm.editions.length > 1 && (
            <div className="card">
              <span className="label">Ausgaben</span>
              <ul style={{ margin: '4px 0 0', paddingLeft: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 4 }}>
                {norm.editions.map((e) => (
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
