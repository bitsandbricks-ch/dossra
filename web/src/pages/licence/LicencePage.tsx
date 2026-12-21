/**
 * System › Lizenz (/admin/lizenz, routed in pages/admin/routes.tsx): what the licence says, and a field to paste a new key (renewal or first install).
 * Admins only. Without a valid key indexing pauses; search keeps working (docs/licensing.md).
 */
import { Button, Textarea } from '@mantine/core';
import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../../api';
import { AdminTabs } from '../admin/common';
import { day, getLicence, installLicence, STATE_LABELS, type LicenceInfo } from './api';

export function LicencePage() {
  const [info, setInfo] = useState<LicenceInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);

  const load = useCallback(() => {
    getLicence().then(setInfo, (err) => setError(err instanceof ApiError ? err.message : 'Laden fehlgeschlagen.'));
  }, []);
  useEffect(load, [load]);

  async function install() {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      setInfo(await installLicence(text));
      setText('');
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Installieren fehlgeschlagen.');
    } finally {
      setBusy(false);
    }
  }

  if (info === null && !error) return (<><AdminTabs /><div className="label">Lädt …</div></>);
  const lic = info?.licence;

  return (
    <>
    <AdminTabs />
    <div className="licence-page">

      {info && (
        <section className="notice">
          <span className="label">Status</span>
          <div className="licence-state">
            <b>{STATE_LABELS[info.state] ?? info.state}</b>
            {' · '}
            {info.indexing ? 'Indexierung läuft' : 'Indexierung pausiert, die Suche läuft weiter'}
          </div>
          {info.warnings.map((w) => (
            <div key={w} className="warn-note">{w}</div>
          ))}
          {lic && (
            <dl className="licence-facts">
              <dt>Lizenziert für</dt>
              <dd>{lic.licensee.name}{lic.licensee.reference ? ` (${lic.licensee.reference})` : ''}</dd>
              <dt>Gültig</dt>
              <dd className="mono">{day(lic.not_before)} – {day(lic.expires_at)}</dd>
              <dt>Übergangsfrist bis</dt>
              <dd className="mono">{day(lic.grace_ends_at)}</dd>
              <dt>Personen</dt>
              <dd className="mono">{info.usage?.users ?? 0} von {info.limits?.users ?? 'unbegrenzt'}</dd>
              <dt>Quellen</dt>
              <dd className="mono">{info.usage?.sources ?? 0} von {info.limits?.sources ?? 'unbegrenzt'}</dd>
              <dt>Nummer</dt>
              <dd className="mono">{lic.licence_id}{lic.evaluation ? ' · Testlizenz' : ''}{info.dev_key ? ' · Entwicklungsschlüssel' : ''}</dd>
            </dl>
          )}
        </section>
      )}

      <section className="notice">
        <span className="label">Lizenzschlüssel eintragen</span>
        <div>Füge den ganzen Schlüssel ein, mit den Zeilen BEGIN und END. Ein neuer Schlüssel ersetzt den alten, sobald er gilt.</div>
        <Textarea
          aria-label="Lizenzschlüssel"
          placeholder="-----BEGIN DOSSRA LICENCE-----"
          autosize
          minRows={6}
          maxRows={14}
          value={text}
          onChange={(e) => setText(e.currentTarget.value)}
          styles={{ input: { fontFamily: 'var(--bnb-font-mono)', fontSize: 12 } }}
        />
        {error && <div className="warn-note" role="alert"><b>Fehler:</b> {error}</div>}
        {saved && <div role="status">Lizenzschlüssel installiert.</div>}
        <div>
          <Button onClick={() => void install()} loading={busy} disabled={!text.trim()}>
            Installieren
          </Button>
        </div>
      </section>
    </div>
    </>
  );
}
