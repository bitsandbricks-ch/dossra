/**
 * /einrichtung, board "Idee 19": "Wofür nutzt du Dossra?". Admins see it once, on the first start; the preset sets the
 * switches under System › Funktionen and the names (Projekte -> Mandanten). It can be changed there at any time.
 * "Später" keeps the default (Architekturbüro) and does not ask again.
 */
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useRefreshMe } from '../../auth';
import { PRESET_TEXT, useFeatures, type PresetKey } from '../../features';
import '../admin/admin.css';
import { saveFeatures } from '../admin/api';
import { ErrorBox } from '../admin/common';

export function SetupPage() {
  const current = useFeatures();
  const refresh = useRefreshMe();
  const navigate = useNavigate();
  const [preset, setPreset] = useState<PresetKey>(current.preset);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (p: PresetKey, to: string) => {
    setBusy(true);
    try {
      await saveFeatures({ preset: p });
      await refresh();
      navigate(to, { replace: true });
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="admin">
      <div className="setup-head">
        <h1>Wofür nutzt du Dossra?</h1>
        <span>Einrichtung</span>
      </div>
      <ErrorBox message={error} />
      <div className="setup-body">
        <div className="setup-grid" role="radiogroup" aria-label="Vorlage">
          {PRESET_TEXT.map((p) => (
            <button key={p.key} type="button" role="radio" aria-checked={preset === p.key}
              className={'setup-card' + (preset === p.key ? ' selected' : '')} onClick={() => setPreset(p.key)}>
              <b>{p.title}</b>
              <span className="help">{p.key === 'eigene' ? 'Alles selbst wählen unter System › Funktionen' : p.help}</span>
              <span className="setup-chips">{p.chips.map((c) => <span key={c}>{c}</span>)}</span>
            </button>
          ))}
        </div>
        <div className="setup-side">
          <section className="card fx-note">
            <b>Beim ersten Start</b>
            <div>Die Vorlage kannst du jederzeit unter System › Funktionen wechseln.</div>
            <div>Sie stellt nur Funktionen und Namen ein, zum Beispiel heisst «Projekte» bei Treuhand «Mandanten» und bei
              Immobilien «Liegenschaften».</div>
            <div>Der Kern bleibt immer gleich: Dateisuche, Texterkennung, Merkliste und Doppelte.</div>
          </section>
        </div>
      </div>
      <div className="setup-actions">
        <button type="button" className="plain-button setup-later" disabled={busy}
          onClick={() => void save(current.preset, '/')}>Später</button>
        <button type="button" className="primary-button" disabled={busy}
          onClick={() => void save(preset, '/admin/funktionen')}>Weiter</button>
      </div>
    </div>
  );
}
