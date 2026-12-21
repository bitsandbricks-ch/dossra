/**
 * /normen: the office's norm register as a Planliste. Filter by text, status and publisher (kept in the URL, so a
 * filtered list can be shared). Admins can register a norm and import a CSV register.
 */
import { Select } from '@mantine/core';
import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { isAdmin, useMe } from '../../auth';
import { formatDate } from '../../format';
import { listNorms, NORM_STATUSES, normLabel, type NormRow } from './api';
import { ImportModal } from './EditionAndImport';
import { NormForm } from './NormForm';
import { NormStatus, PageHead, RegisterNotice, UNVERIFIED_TEXT } from './NormStatus';

export function NormListPage() {
  const admin = isAdmin(useMe());
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const status = params.get('status');
  const publisher = params.get('herausgeber');
  const [text, setText] = useState(q);
  const [rows, setRows] = useState<NormRow[] | null>(null);
  const [publishers, setPublishers] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [reload, setReload] = useState(0);

  const setParam = (key: string, value: string | null) =>
    setParams((p) => {
      const next = new URLSearchParams(p);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });

  // Typing waits a moment before it filters, so the list does not jump on every key.
  useEffect(() => {
    const t = setTimeout(() => {
      if (text.trim() !== q) setParam('q', text.trim() || null);
    }, 250);
    return () => clearTimeout(t);
  }, [text]);

  useEffect(() => {
    let live = true;
    listNorms({ q, status, publisher }).then(
      (r) => live && (setRows(r), setError(null)),
      (e: Error) => live && setError(e.message),
    );
    return () => {
      live = false;
    };
  }, [q, status, publisher, reload]);

  // The publisher filter offers every publisher in the register, not only those in the filtered list.
  useEffect(() => {
    listNorms().then((all) => setPublishers([...new Set(all.map((n) => n.publisher))].sort()), () => {});
  }, [reload]);

  return (
    <div className="reg">
      <PageHead label="Normen" title="Normenregister">
        {admin && (
          <>
            <button type="button" className="soft-button" onClick={() => setImportOpen(true)}>
              CSV importieren
            </button>
            <button type="button" className="primary-button" onClick={() => setFormOpen(true)}>
              Norm erfassen
            </button>
          </>
        )}
      </PageHead>
      <section className="card" aria-label="Register durchsuchen">
        <span className="label">Normen, Richtlinien und Vorschriften</span>
        <input className="search-input" placeholder="Nummer, Titel oder Stichwort" aria-label="Register durchsuchen"
          value={text} onChange={(e) => setText(e.currentTarget.value)} />
        <div className="search-meta">
          {NORM_STATUSES.map((s) => (
            <button key={s} type="button" className={status === s ? 'chip' : 'chip-add'} aria-pressed={status === s}
              onClick={() => setParam('status', status === s ? null : s)}>
              {s}
            </button>
          ))}
          <Select aria-label="Herausgeber" placeholder="Alle Herausgeber" data={publishers} value={publisher} clearable size="xs" w={180}
            onChange={(v) => setParam('herausgeber', v)} />
          {rows && (
            <span>
              <b className="mono">{rows.length}</b> {rows.length === 1 ? 'Eintrag' : 'Einträge'}
            </span>
          )}
        </div>
        <RegisterNotice />
      </section>

      {message && (
        <div className="notice" role="status">
          {message}
        </div>
      )}
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {rows && rows.length === 0 && !error && (
        <div className="notice">
          <span className="label">Nicht gefunden</span>
          <div>Kein Eintrag im Register passt zu diesem Filter.</div>
        </div>
      )}
      {rows && rows.length > 0 && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr>
                <th>Nummer</th>
                <th>Titel</th>
                <th>Status</th>
                <th>Gilt ab</th>
                <th>Projekte</th>
                <th>Geprüft</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((n) => (
                <tr key={n.id} onClick={() => navigate(`/normen/${n.id}`)}>
                  <td className="cell-mono">
                    <a href={`/normen/${n.id}`} className="norm-code" style={{ fontSize: 14, textDecoration: 'none' }}
                      onClick={(e) => {
                        e.preventDefault();
                        navigate(`/normen/${n.id}`);
                      }}>
                      {normLabel(n)}
                    </a>
                  </td>
                  <td>
                    <div className="doc-name">{n.title}</div>
                    {n.topics.length > 0 && <div className="path">{n.topics.join(' · ')}</div>}
                    {!n.verified && <div style={{ marginTop: 3, fontSize: 12, color: '#8a5700' }}>{UNVERIFIED_TEXT}</div>}
                  </td>
                  <td>
                    <NormStatus status={n.status} />
                  </td>
                  <td className="cell-mono">{formatDate(n.valid_from)}</td>
                  <td className="cell-mono">{n.projects || ''}</td>
                  <td className="cell-mono">{n.verified ? 'ja' : 'offen'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <NormForm norm={null} opened={formOpen} onClose={() => setFormOpen(false)}
        onSaved={(n) => {
          setFormOpen(false);
          navigate(`/normen/${n.id}`);
        }} />
      <ImportModal opened={importOpen} onClose={() => setImportOpen(false)}
        onDone={(count) => {
          setImportOpen(false);
          setMessage(`${count} ${count === 1 ? 'Eintrag' : 'Einträge'} importiert.`);
          setReload((x) => x + 1);
        }} />
    </div>
  );
}
