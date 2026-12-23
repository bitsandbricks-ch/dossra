/** Exports the office got from the canton, uploaded for one parcel (docs/grundstuecke.md). */
import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../../api';
import { formatDate } from '../../format';
import { deleteImport, importUrl, parcelImports, uploadImport, type ParcelImports } from './api';

export function ImportsCard({ parcelId }: { parcelId: string }) {
  const [d, setD] = useState<ParcelImports | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let live = true;
    setD(null);
    setError(null);
    parcelImports(parcelId).then((x) => live && setD(x), (e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [parcelId]);

  async function run(action: () => Promise<ParcelImports>) {
    setBusy(true);
    setError(null);
    try {
      setD(await action());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das ging nicht. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
      if (input.current) input.current.value = '';
    }
  }

  return (
    <section id="importe" className="card parcel-card parcel-section" aria-label="Importe vom Kanton">
      <h2 className="parcel-card-title">Importe vom Kanton</h2>
      {error && <div className="notice error" role="alert">{error}</div>}
      {d?.items.length === 0 && !d.refusal && (
        <p className="parcel-pending">Noch nichts importiert. Lade einen Auszug hoch, den ihr vom Kanton bekommen habt.</p>
      )}
      {d?.items.map((i) => (
        <article key={i.id} className="parcel-import">
          <div className="parcel-import-head">
            <a href={importUrl(parcelId, i.id)}>{i.name}</a>
            {i.can_delete && (
              <button type="button" className="ghost-button" disabled={busy} aria-label={`${i.name} löschen`}
                onClick={() => run(() => deleteImport(parcelId, i.id))}>
                Löschen
              </button>
            )}
          </div>
          {i.facts.length > 0 && (
            <dl className="parcel-facts">
              {i.facts.map((f) => <div key={f.label} className="parcel-fact"><dt>{f.label}</dt><dd>{f.value}</dd></div>)}
            </dl>
          )}
          {i.features.map((f, n) => (
            <details key={n}>
              <summary>{f.layer}</summary>
              <dl className="parcel-facts">
                {Object.entries(f.values).map(([k, v]) => <div key={k} className="parcel-fact"><dt>{k}</dt><dd>{v}</dd></div>)}
              </dl>
            </details>
          ))}
          <p className="parcel-source">
            Quelle: {i.source}. Importiert am {formatDate(i.created_at)} von {i.uploaded_by}.
            {!i.egrid_found && ' Die Datei nennt den E-GRID dieser Parzelle nicht.'}
          </p>
        </article>
      ))}
      {d?.refusal && <p className="parcel-pending">{d.refusal}</p>}
      {d && !d.refusal && (
        <>
          <div className="parcel-actions">
            <label className={`ghost-button parcel-upload${busy ? ' disabled' : ''}`}>
              {busy ? 'Wird geprüft …' : 'Datei importieren'}
              <input ref={input} type="file" accept=".pdf,.json,.geojson,.gpkg" disabled={busy} className="parcel-upload-input"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void run(() => uploadImport(parcelId, file));
                }} />
            </label>
          </div>
          <p className="parcel-note">
            {d.formats}. Die Datei bleibt in Dossra und kommt nicht aufs NAS. Grundbuchauszüge gehören in den
            Projektordner, weil Dossra keine Eigentümerdaten speichert.{' '}
            {d.terms_url && <a href={d.terms_url} target="_blank" rel="noreferrer">Nutzungsbedingungen ↗</a>}
          </p>
        </>
      )}
    </section>
  );
}
