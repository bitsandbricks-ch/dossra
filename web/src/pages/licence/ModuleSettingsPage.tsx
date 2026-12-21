/**
 * /admin/lizenz/:id: the settings of one module. What it uses, the cantons and the federal data parts, each with a
 * switch, next to the licence facts.
 *
 * The page keeps no switches of its own: content and areas are those of System › Funktionen, cantons and data parts
 * those of "Daten aus Bund und Kantonen". The licence decides first: a canton it does not cover is locked here, and
 * the server refuses it too (docs/licensing.md).
 */
import { Modal } from '@mantine/core';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useRefreshMe } from '../../auth';
import { saveFeatures, switchData } from '../admin/api';
import { AdminTabs, ErrorBox, Loading, useLoad } from '../admin/common';
import { SwitchRow } from '../admin/FeaturesPage';
import { calendarDay, getModuleSettings, type CantonSwitch, type ModuleInfo, type ModuleSettings, type ModuleSwitch } from './api';
import { CHIP_TONE } from './ModulesPage';

export function ModuleSettingsPage() {
  const { id = '' } = useParams();
  const { data, error, setData } = useLoad(() => getModuleSettings(id), [id]);
  const refreshMe = useRefreshMe();
  const [confirm, setConfirm] = useState<ModuleSwitch | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  /** Runs a change, then reads the page again: also after an error, because part of "Alle aus" may have worked. */
  async function run(change: () => Promise<string>) {
    setBusy(true);
    setFailure(null);
    setMessage(null);
    try {
      setMessage(await change());
    } catch (e) {
      setFailure((e as Error).message);
    }
    try {
      setData(await getModuleSettings(id));
    } catch (e) {
      setFailure((e as Error).message);
    }
    setBusy(false);
  }

  const saveSwitch = (x: ModuleSwitch, on: boolean) => {
    setConfirm(null);
    return run(async () => {
      const next = await saveFeatures({ [x.store]: { [x.key]: on } });
      await refreshMe();
      return next.reread?.length ? 'Gespeichert. Dossra liest die betroffenen Dateien neu (siehe Aufgaben).' : 'Gespeichert.';
    });
  };

  const saveData = (keys: string[], on: boolean) => run(async () => {
    for (const key of keys) await switchData(key, on);
    return 'Gespeichert.';
  });

  const locked = !data?.module.writable;
  return (
    <>
      <AdminTabs />
      <Link to="/admin/lizenz" className="ms-back">‹ Module und Lizenz</Link>
      <ErrorBox message={error ?? failure} />
      {!data && !error && <Loading />}
      {data && (
        <>
          <div className="ms-head">
            <h2>{data.module.name}</h2>
            <span className={`mod-chip tone-${CHIP_TONE[data.module.state]}`}>{data.module.label}</span>
            <span className="mod-muted">{data.module.tagline}</span>
            <span className="ms-message" role="status">{message}</span>
          </div>
          {locked && (
            <div className="warn-note">
              {data.module.state === 'expired'
                ? 'Das Modul ist abgelaufen. Seine Daten bleiben lesbar, die Einstellungen sind gesperrt.'
                : 'Das Modul ist nicht lizenziert. Die Einstellungen sind gesperrt.'}
              {' '}<Link to="/admin/lizenz">Lizenzschlüssel eintragen</Link>
            </div>
          )}
          <div className="mod-layout">
            <div className="ms-main">
              {data.switches.length > 0 && (
                <section className="card fx-card" aria-labelledby="ms-uses">
                  <h2 id="ms-uses" className="fx-title">Funktionen</h2>
                  <p className="fx-intro">Dieselben Schalter wie unter <Link to="/admin/funktionen">Funktionen</Link>. Sie gelten für das ganze Büro.</p>
                  {data.switches.map((x) => (
                    <SwitchRow key={x.key} id={`ms-s-${x.key}`} label={x.label} help={x.help} on={x.on} disabled={busy || locked}
                      onChange={(on) => (x.store === 'content' && !on ? setConfirm(x) : void saveSwitch(x, on))} />
                  ))}
                </section>
              )}
              {data.cantons && <Cantons cantons={data.cantons} disabled={busy || locked} onChange={saveData} />}
              {data.data && <FederalData data={data.data} disabled={busy || locked} onChange={saveData} />}
              {data.switches.length === 0 && !data.cantons && (
                <section className="card fx-card">Dieses Modul hat noch keine Einstellungen.</section>
              )}
            </div>
            <aside className="mod-side"><LicenceFacts module={data.module} /></aside>
          </div>
        </>
      )}

      <Modal radius="lg" opened={confirm !== null} onClose={() => setConfirm(null)} centered title={`${confirm?.label} ausschalten?`}>
        <p style={{ marginTop: 0 }}>
          Dossra liest diese Dateien neu und behält im Index nur Name und Ordner. Wieder einschalten liest sie erneut.
        </p>
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={() => confirm && void saveSwitch(confirm, false)}>Ausschalten</button>
          <button type="button" className="open-button" onClick={() => setConfirm(null)}>Abbrechen</button>
        </div>
      </Modal>
    </>
  );
}

function Cantons({ cantons, disabled, onChange }: {
  cantons: CantonSwitch[]; disabled: boolean; onChange: (keys: string[], on: boolean) => void;
}) {
  const licensed = cantons.filter((c) => c.licensed);
  const others = cantons.filter((c) => !c.licensed);
  const on = licensed.filter((c) => c.on);
  const off = licensed.filter((c) => !c.on);
  return (
    <section className="card fx-card" aria-labelledby="ms-cantons">
      <div className="ms-card-head">
        <h2 id="ms-cantons" className="fx-title">Kantone</h2>
        <span className="mod-muted">{on.length} von {licensed.length} ein</span>
        {licensed.length > 1 && (
          <>
            <button type="button" className="link-button" disabled={disabled || off.length === 0} onClick={() => onChange(off.map((c) => c.key), true)}>Alle ein</button>
            <button type="button" className="link-button" disabled={disabled || on.length === 0} onClick={() => onChange(on.map((c) => c.key), false)}>Alle aus</button>
          </>
        )}
      </div>
      <p className="fx-intro">
        Aus = Dossra fragt für diesen Kanton keine Grundstücke und keinen ÖREB-Kataster mehr ab. Schon gespeicherte
        Grundstücke bleiben lesbar.
      </p>
      {licensed.length === 0 && <div className="mod-muted">Deine Lizenz enthält keinen Kanton.</div>}
      <div className="ms-cantons">
        {licensed.map((c) => (
          <SwitchRow key={c.key} id={`ms-c-${c.key}`} label={c.name} help={c.code} on={c.on} disabled={disabled}
            onChange={(v) => onChange([c.key], v)} />
        ))}
      </div>
      {others.length > 0 && (
        <div className="ms-unlicensed">
          <div className="mod-label">Nicht lizenziert</div>
          <div>{others.map((c) => c.name).join(', ')}</div>
          <div className="mod-muted">Weitere Kantone schaltet ein neuer Lizenzschlüssel frei.</div>
        </div>
      )}
    </section>
  );
}

function FederalData({ data, disabled, onChange }: {
  data: NonNullable<ModuleSettings['data']>; disabled: boolean; onChange: (keys: string[], on: boolean) => void;
}) {
  return (
    <section className="card fx-card" aria-labelledby="ms-data">
      <h2 id="ms-data" className="fx-title">Daten vom Bund</h2>
      <p className="fx-intro">
        Aus = nicht abgefragt, gespeicherte Einträge werden gelöscht. Quellen und Bedingungen stehen
        unter <Link to="/admin/funktionen/daten">Daten aus Bund und Kantonen</Link>.
      </p>
      <SwitchRow id="ms-d-all" label="Schweiz" help="Hauptschalter für alle Teile unten" on={data.enabled} disabled={disabled}
        onChange={(v) => onChange([data.key], v)} />
      <div className="ms-parts">
        {data.parts.map((x) => (
          <SwitchRow key={x.key} id={`ms-d-${x.key}`} label={x.name} help={`${x.description} · ${x.source}`}
            pill={x.mode === 'pending' ? 'Zugang wird geklärt' : undefined}
            on={x.switched_on && data.enabled} disabled={disabled || !data.enabled} onChange={(v) => onChange([x.key], v)} />
        ))}
      </div>
    </section>
  );
}

function LicenceFacts({ module: m }: { module: ModuleInfo }) {
  return (
    <section className="card mod-key" aria-label="Lizenz">
      <h2>Lizenz</h2>
      <dl className="licence-facts">
        <dt>Status</dt>
        <dd>{m.label}</dd>
        <dt>Lizenziert bis</dt>
        <dd>{m.until ? calendarDay(m.until) : m.state === 'active' ? 'Testinstallation, ohne Ende' : '–'}</dd>
        <dt>Enthalten</dt>
        <dd>{m.includes.join(', ')}</dd>
      </dl>
      {m.add_ons.length > 0 && (
        <>
          <div className="mod-label">Zusatzinhalte</div>
          <ul className="mod-addons">
            {m.add_ons.map((a) => (
              <li key={a.id}>
                <span className={`mod-box${a.licensed ? ' on' : ''}`} aria-hidden="true" />
                <span className="mod-addon-label">{a.label}</span>
                <span className="mod-addon-note">
                  {!a.licensed ? 'nicht lizenziert' : a.until ? `bis ${calendarDay(a.until)}` : 'frei'}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="mod-muted">Läuft das Modul aus, bleiben seine Daten lesbar und die Suche läuft weiter.</div>
    </section>
  );
}
