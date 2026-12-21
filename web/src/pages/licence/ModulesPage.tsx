/**
 * System › Module und Lizenz (/admin/lizenz, routed in pages/admin/routes.tsx), board "Idee 20: Dossra Basis plus
 * Module". Shows Dossra Basis, the six modules with their add-ons and state, and the licence key (entry in a dialog).
 * Admins only. A licence never locks data away: an ended module stays readable and search keeps working
 * (docs/licensing.md, ADR-0001).
 */
import { Modal, Textarea } from '@mantine/core';
import { useState } from 'react';
import { ApiError } from '../../api';
import { LogoMark } from '../../shell/Logo';
import { AdminTabs, ErrorBox, Loading, useLoad } from '../admin/common';
import {
  calendarDay, day, getLicence, getModules, installLicence, STATE_LABELS,
  type LicenceInfo, type ModuleInfo, type ModuleState,
} from './api';

const CHIP_TONE: Record<ModuleState, string> = {
  active: 'green', trial: 'blue', grace: 'amber', expired: 'amber', not_licensed: 'grey',
};

/** Tone of the Basis chip, by licence state. */
const BASIS_TONE: Record<string, string> = {
  valid: 'green', expiring: 'amber', grace: 'amber', lab: 'blue', development: 'blue',
  missing: 'red', expired: 'red', invalid: 'red', not_yet_valid: 'amber',
};

/** "DXL-20270101-7K2FQ9AB" -> "DXL-20270101-…-AB", like the mock. Short numbers stay whole. */
export function shortLicenceId(id: string): string {
  if (id.length <= 16) return id;
  const parts = id.split('-');
  return parts.length >= 3 ? `${parts[0]}-${parts[1]}-…-${id.slice(-2)}` : `${id.slice(0, 10)}…${id.slice(-2)}`;
}

type Dialog = { kind: 'key' } | { kind: 'trial' | 'details'; module: ModuleInfo } | null;

export function ModulesPage() {
  const licence = useLoad(getLicence);
  const modules = useLoad(getModules);
  const [dialog, setDialog] = useState<Dialog>(null);

  const info = licence.data;
  const reload = (next: LicenceInfo) => {
    licence.setData(next);
    modules.reload();
  };

  return (
    <>
      <AdminTabs />
      <ErrorBox message={licence.error ?? modules.error} />
      {(!info || !modules.data) && !licence.error && !modules.error && <Loading />}
      {info && modules.data && (
        <div className="mod-page">
          <BasisCard info={info} includes={modules.data.basis.includes} name={modules.data.basis.name} />
          <div className="mod-layout">
            <div className="mod-grid">
              {modules.data.modules.map((m) => (
                <ModuleCard key={m.id} module={m} onAction={() => setDialog(
                  m.state === 'not_licensed' ? { kind: 'trial', module: m }
                    : m.state === 'active' ? { kind: 'details', module: m } : { kind: 'key' },
                )} />
              ))}
            </div>
            <aside className="mod-side">
              <section className="card mod-how">
                <h2>Wie es funktioniert</h2>
                <div>Ein Lizenzschlüssel enthält Basis, Module und Zusatzinhalte. Neuer Schlüssel = neue Module, ohne Neuinstallation.</div>
                <div>Mehrere Module gleichzeitig möglich, zum Beispiel Architektur + Privat.</div>
                <div>Läuft ein Modul aus: Daten bleiben, Seiten werden nur noch gelesen, Suche nach Dateien geht weiter.</div>
                <div>Zusatzinhalte laden wir als Pakete herunter (Normenregister, Kantonsdaten), signiert und mit Datum.</div>
              </section>
              <KeyCard info={info} onEnter={() => setDialog({ kind: 'key' })} />
            </aside>
          </div>
        </div>
      )}
      <KeyDialog opened={dialog?.kind === 'key'} onClose={() => setDialog(null)} onInstalled={reload} />
      {dialog?.kind === 'trial' && (
        <TrialDialog module={dialog.module} licenceId={info?.licence?.licence_id ?? null}
          onClose={() => setDialog(null)} onEnterKey={() => setDialog({ kind: 'key' })} />
      )}
      {dialog?.kind === 'details' && <DetailsDialog module={dialog.module} onClose={() => setDialog(null)} />}
    </>
  );
}

function BasisCard({ info, name, includes }: { info: LicenceInfo; name: string; includes: string[] }) {
  const lic = info.licence;
  const label = info.state === 'valid' ? 'Aktiv' : (STATE_LABELS[info.state] ?? info.state);
  return (
    <section className="card mod-basis" aria-label={name}>
      <LogoMark size={34} />
      <div className="mod-basis-text">
        <div className="mod-basis-head">
          <b>{name}</b>
          <span className={`mod-chip tone-${BASIS_TONE[info.state] ?? 'grey'}`}>{label}</span>
        </div>
        <div className="mod-muted">Immer dabei: {includes.join(', ')}</div>
      </div>
      <div className="mod-basis-licence">
        {lic ? (
          <>
            Lizenz <span className="mono">{shortLicenceId(lic.licence_id)}</span><br />
            gültig bis {day(lic.expires_at)} · {info.limits?.users != null ? `${info.limits.users} Personen` : 'Personen unbegrenzt'}
          </>
        ) : (
          <>Kein Lizenzschlüssel<br />{info.indexing ? 'Indexierung läuft' : 'Indexierung pausiert, Suche läuft'}</>
        )}
      </div>
    </section>
  );
}

function ModuleCard({ module: m, onAction }: { module: ModuleInfo; onAction: () => void }) {
  return (
    <section className={`card mod-card${m.state === 'active' ? ' on' : ''}`} aria-label={m.name}>
      <div className="mod-card-head">
        <h2>{m.name}</h2>
        <span className={`mod-chip tone-${CHIP_TONE[m.state]}`}>{m.label}</span>
      </div>
      <div className="mod-muted">{m.tagline}</div>
      <div className="mod-label">Enthalten</div>
      <ul className="mod-includes">
        {m.includes.map((x) => <li key={x}>{x}</li>)}
      </ul>
      {m.add_ons.length > 0 && (
        <>
          <div className="mod-label">Zusatzinhalte</div>
          <ul className="mod-addons">
            {m.add_ons.map((a) => (
              <li key={a.id}>
                <span className={`mod-box${a.licensed ? ' on' : ''}`} aria-hidden="true" />
                <span className="visually-hidden">{a.licensed ? 'lizenziert: ' : 'nicht lizenziert: '}</span>
                <span className="mod-addon-label">{a.label}</span>
                <span className="mod-addon-note">{a.note}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="mod-card-foot">
        {m.state === 'active' && <button type="button" className="plain-button" onClick={onAction}>Einstellungen</button>}
        {(m.state === 'trial' || m.state === 'grace' || m.state === 'expired') && (
          <button type="button" className="primary-button small" onClick={onAction}>Lizenz eingeben</button>
        )}
        {m.state === 'not_licensed' && <button type="button" className="open-button" onClick={onAction}>30 Tage testen</button>}
      </div>
    </section>
  );
}

function KeyCard({ info, onEnter }: { info: LicenceInfo; onEnter: () => void }) {
  const lic = info.licence;
  return (
    <section className="card mod-key">
      <h2>Lizenzschlüssel</h2>
      <div className="mod-key-state">
        <b>{STATE_LABELS[info.state] ?? info.state}</b>
        {' · '}
        {info.indexing ? 'Indexierung läuft' : 'Indexierung pausiert, die Suche läuft weiter'}
      </div>
      {info.warnings.map((w) => <div key={w} className="warn-note">{w}</div>)}
      {lic && (
        <dl className="licence-facts">
          <dt>Lizenziert für</dt>
          <dd>{lic.licensee.name}{lic.licensee.reference ? ` (${lic.licensee.reference})` : ''}</dd>
          <dt>Gültig</dt>
          <dd className="mono">{day(lic.not_before)} – {day(lic.expires_at)}</dd>
          <dt>Übergang bis</dt>
          <dd className="mono">{day(lic.grace_ends_at)}</dd>
          <dt>Personen</dt>
          <dd className="mono">{info.usage?.users ?? 0} von {info.limits?.users ?? 'unbegrenzt'}</dd>
          <dt>Quellen</dt>
          <dd className="mono">{info.usage?.sources ?? 0} von {info.limits?.sources ?? 'unbegrenzt'}</dd>
          <dt>Nummer</dt>
          <dd className="mono">{lic.licence_id}{lic.evaluation ? ' · Testlizenz' : ''}{info.dev_key ? ' · Entwicklungsschlüssel' : ''}</dd>
        </dl>
      )}
      <div><button type="button" className="plain-button" onClick={onEnter}>Schlüssel eintragen</button></div>
    </section>
  );
}

function KeyDialog({ opened, onClose, onInstalled }: {
  opened: boolean; onClose: () => void; onInstalled: (info: LicenceInfo) => void;
}) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function install() {
    setBusy(true);
    setError(null);
    try {
      onInstalled(await installLicence(text));
      setText('');
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Installieren fehlgeschlagen.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal radius="lg" size="lg" opened={opened} onClose={onClose} title="Lizenzschlüssel eintragen" centered>
      <div className="mod-dialog">
        <div>Füge den ganzen Schlüssel ein, mit den Zeilen BEGIN und END. Ein neuer Schlüssel ersetzt den alten, sobald er gilt. Module und Zusatzinhalte schalten sich ohne Neuinstallation ein.</div>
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
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={() => void install()} disabled={busy || !text.trim()}>
            {busy ? 'Installiert …' : 'Installieren'}
          </button>
          <button type="button" className="plain-button" onClick={onClose}>Abbrechen</button>
        </div>
      </div>
    </Modal>
  );
}

function TrialDialog({ module: m, licenceId, onClose, onEnterKey }: {
  module: ModuleInfo; licenceId: string | null; onClose: () => void; onEnterKey: () => void;
}) {
  return (
    <Modal radius="lg" opened onClose={onClose} title={`${m.name} 30 Tage testen`} centered>
      <div className="mod-dialog">
        <div>
          Für den Test brauchst du einen Testschlüssel von BitsAndBricks. Er schaltet das Modul 30 Tage frei, ohne
          Neuinstallation. Danach bleiben die Daten lesbar.
        </div>
        {licenceId && <div>Gib bei der Anfrage deine Lizenznummer an: <span className="mono">{licenceId}</span></div>}
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={onEnterKey}>Schlüssel eintragen</button>
          <button type="button" className="plain-button" onClick={onClose}>Schliessen</button>
        </div>
      </div>
    </Modal>
  );
}

function DetailsDialog({ module: m, onClose }: { module: ModuleInfo; onClose: () => void }) {
  return (
    <Modal radius="lg" opened onClose={onClose} title={m.name} centered>
      <div className="mod-dialog">
        <dl className="licence-facts">
          <dt>Status</dt>
          <dd>{m.label}</dd>
          <dt>Lizenziert bis</dt>
          <dd className="mono">{m.until ? calendarDay(m.until) : 'Testinstallation, ohne Ende'}</dd>
          <dt>Enthalten</dt>
          <dd>{m.includes.join(', ')}</dd>
          {m.add_ons.map((a) => (
            <div key={a.id} style={{ display: 'contents' }}>
              <dt>{a.label}</dt>
              <dd>{a.licensed ? `lizenziert${a.until ? ` bis ${calendarDay(a.until)}` : ''}` : 'nicht lizenziert'}</dd>
            </div>
          ))}
        </dl>
        <div className="mod-muted">Läuft das Modul aus, bleiben seine Daten lesbar und die Suche läuft weiter.</div>
        <div className="admin-actions">
          <button type="button" className="plain-button" onClick={onClose}>Schliessen</button>
        </div>
      </div>
    </Modal>
  );
}
