/**
 * /admin/funktionen, board "Idee 12": the preset, what Dossra reads (Inhalte) and what the office sees (Bereiche).
 *
 * Switching content off asks first, because Dossra then reads those files again and keeps only name and folder.
 * Switching content on starts the same re-read, with text. Areas only hide things (rail, filters, norms in search);
 * their data stays. After every change /me is asked again so the rail follows at once.
 */
import { Modal } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useRefreshMe } from '../../auth';
import {
  areaText, CONTENT_TEXT, PRESET_TEXT, presetTitle, type ContentKey, type Features,
} from '../../features';
import { sectionsFor } from '../../shell/nav';
import { getFeatures, saveFeatures, type FeaturesInput } from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';

/** A pending change that switches content off, waiting for "Ausschalten". */
interface Confirm {
  change: FeaturesInput;
  off: ContentKey[];
}

export function FeaturesPage() {
  const { data, error, setData } = useLoad(getFeatures);
  const refresh = useRefreshMe();
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const apply = async (change: FeaturesInput) => {
    setConfirm(null);
    try {
      const next = await saveFeatures(change);
      setData(next);
      setSaveError(null);
      setMessage(next.reread?.length ? 'Gespeichert. Dossra liest die betroffenen Dateien neu (siehe Aufgaben).' : 'Gespeichert.');
      await refresh();
    } catch (e) {
      setSaveError((e as Error).message);
    }
  };

  /** Asks first when the change switches content off. */
  const change = (c: FeaturesInput) => {
    if (!data) return;
    const after = c.preset && c.preset !== 'eigene' ? data.presets[c.preset].content : { ...data.content, ...c.content };
    const off = CONTENT_TEXT.map((t) => t.key).filter((k) => data.content[k] && !after[k]);
    if (off.length) setConfirm({ change: c, off });
    else void apply(c);
  };

  return (
    <>
      <AdminTabs />
      <ErrorBox message={error ?? saveError} />
      {!data && !error && <Loading />}
      {data && (
        <>
          <section className="card fx-card" aria-labelledby="fx-preset">
            <h2 id="fx-preset" className="fx-title">Vorlage</h2>
            <div className="fx-presets" role="radiogroup" aria-labelledby="fx-preset">
              {PRESET_TEXT.map((p) => (
                <button key={p.key} type="button" role="radio" aria-checked={data.preset === p.key}
                  className={'fx-preset' + (data.preset === p.key ? ' selected' : '')}
                  onClick={() => data.preset !== p.key && change({ preset: p.key })}>
                  <b>{p.title}</b>
                  <span>{p.help}</span>
                </button>
              ))}
            </div>
          </section>

          <div className="fx-columns">
            <section className="card fx-card" aria-labelledby="fx-content">
              <h2 id="fx-content" className="fx-title">Inhalte</h2>
              <p className="fx-intro">Was Dossra liest und indexiert. Aus = wird nicht gelesen, spart Zeit und Platz.</p>
              {CONTENT_TEXT.map((t) => (
                <SwitchRow key={t.key} id={`fx-c-${t.key}`} label={t.label} help={t.help} pill={t.pill}
                  on={data.content[t.key]} onChange={(v) => change({ content: { [t.key]: v } })} />
              ))}
            </section>

            <section className="card fx-card" aria-labelledby="fx-areas">
              <h2 id="fx-areas" className="fx-title">Bereiche</h2>
              <p className="fx-intro">Aus = verschwindet aus der Seitenleiste, der Suche und den Filtern.</p>
              {areaText(data.labels).map((t) => (
                <SwitchRow key={t.key} id={`fx-a-${t.key}`} label={t.label} help={t.help} pill={t.pill}
                  on={data.areas[t.key]} onChange={(v) => change({ areas: { [t.key]: v } })} />
              ))}
            </section>

            <div className="fx-side">
              <Preview features={data} />
              <section className="card fx-card fx-note">
                <b>Daten aus Bund und Kantonen</b>
                <div>Grundstücke, Zonen und Gebäude als Module.</div>
                <Link to="/admin/funktionen/daten">Module ansehen</Link>
              </section>
              {message && <div className="fx-message" role="status">{message}</div>}
            </div>
          </div>
        </>
      )}

      <Modal radius="lg" opened={confirm !== null} onClose={() => setConfirm(null)} centered
        title={confirm?.change.preset ? `Vorlage «${presetTitle(confirm.change.preset)}» wählen?` : 'Inhalt ausschalten?'}>
        {confirm && (
          <>
            <p style={{ marginTop: 0 }}>
              Ausgeschaltet: {confirm.off.map((k) => CONTENT_TEXT.find((t) => t.key === k)!.label).join(', ')}.
              Dossra liest diese Dateien neu und behält im Index nur Name und Ordner. Wieder einschalten liest sie
              erneut.
            </p>
            <div className="admin-actions">
              <button type="button" className="primary-button" onClick={() => void apply(confirm.change)}>Ausschalten</button>
              <button type="button" className="open-button" onClick={() => setConfirm(null)}>Abbrechen</button>
            </div>
          </>
        )}
      </Modal>
    </>
  );
}

/** One switch with its label and a grey line below (mock rows: 34 x 20 switch, Waldgrün when on). */
export function SwitchRow({ id, label, help, pill, on, disabled, onChange }: {
  id: string; label: string; help: string; pill?: string; on: boolean; disabled?: boolean; onChange: (on: boolean) => void;
}) {
  return (
    <div className={'fx-row' + (on ? '' : ' off')}>
      <button type="button" role="switch" aria-checked={on} aria-labelledby={id} className="fx-switch" disabled={disabled}
        onClick={() => onChange(!on)}>
        <span className="knob" />
      </button>
      <div className="fx-row-text">
        <div id={id} className="fx-row-label">
          {label}
          {pill && <span className="fx-pill"> {pill}</span>}
        </div>
        <div className="fx-row-help">{help}</div>
      </div>
    </div>
  );
}

/** "So sieht es dann aus": the rail as it will be, and what goes away. */
function Preview({ features }: { features: Features }) {
  const rail = sectionsFor(features).filter((s) => !s.hidden && !s.ai);
  const hidden: string[] = [];
  if (!features.areas.projects) hidden.push(`Filter «${features.labels.project}»`);
  if (!features.areas.norms) hidden.push('Normen in der Suche');
  return (
    <section className="card fx-card fx-note" aria-label="So sieht es dann aus">
      <b>So sieht es dann aus</b>
      <div className="fx-preview">
        <div className="fx-mini-rail" aria-hidden="true">
          {rail.filter((s) => !s.bottom).map((s) => <span key={s.href}>{s.label}</span>)}
          {rail.filter((s) => s.bottom).map((s) => <span key={s.href} className="bottom">{s.label}</span>)}
        </div>
        <div>
          Seitenleiste mit {joinGerman(rail.filter((s) => !s.bottom).map((s) => s.label))}.
          {hidden.length > 0 && ` ${joinGerman(hidden)} ${hidden.length === 1 ? 'fällt' : 'fallen'} weg.`} Daten
          bleiben erhalten: wieder einschalten genügt.
        </div>
      </div>
      <div className="fx-muted">Inhalte ausschalten löscht den Index-Teil nach Rückfrage. Einschalten startet eine Aufgabe «Neu lesen».</div>
    </section>
  );
}

/** ["a", "b", "c"] -> "a, b und c". */
export function joinGerman(items: string[]): string {
  return items.length <= 1 ? (items[0] ?? '') : `${items.slice(0, -1).join(', ')} und ${items[items.length - 1]}`;
}

