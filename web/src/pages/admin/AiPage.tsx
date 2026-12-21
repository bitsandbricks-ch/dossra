/**
 * /admin/ki: which AI answers questions in search, the office's key for it, and what it may read (board "Idee 23b").
 * Server: modules/ai_settings.py. The key is stored encrypted and never comes back; the field only says it is there.
 */
import { Autocomplete, PasswordInput, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import { getAi, saveAi, testAi, type AiInput, type AiProvider, type AiRead, type AiState, type CheckResult } from './api';
import { AdminTabs, CheckLine, ErrorBox, Loading, useLoad } from './common';

/** What the providers say about themselves (checked 21.12.2026, docs/ai-answers.md). */
const PROVIDERS: { key: AiProvider; name: string; standard?: boolean; test?: boolean; where: string; data: string; help: string }[] = [
  { key: 'infomaniak', name: 'Infomaniak', standard: true, where: 'Schweiz', data: 'Laut Anbieter nicht gespeichert und nicht fürs Training genutzt',
    help: 'Im Infomaniak Manager unter «AI Services»: Produktnummer und API-Token.' },
  { key: 'proton', name: 'Proton (Lumo)', where: 'Schweiz und EU', data: 'Laut Anbieter nicht fürs Training genutzt',
    help: 'In Lumo unter «API keys» erstellen. Braucht ein passendes Abo und Guthaben.' },
  { key: 'openai', name: 'OpenAI (ChatGPT)', test: true, where: 'USA', data: 'Laut Anbieter nicht fürs Training genutzt, bis 30 Tage gespeichert',
    help: 'Auf platform.openai.com unter «API keys». Ein ChatGPT-Abo reicht nicht, die API hat eigenes Guthaben.' },
  { key: 'anthropic', name: 'Anthropic (Claude)', test: true, where: 'USA', data: 'Laut Anbieter nicht fürs Training genutzt, bis 30 Tage gespeichert',
    help: 'Auf platform.claude.com unter «API keys». Ein Claude-Abo reicht nicht, die API hat eigenes Guthaben.' },
];

/** What the suggested models are good for. */
const MODELS: Record<string, string> = {
  'gpt-6.2-sol': 'ausgewogen, guter Start',
  'gpt-6.3-astra': 'stärkstes, teurer',
  'gpt-6-luna': 'schnell und günstig',
  'claude-sonnet-5-6': 'ausgewogen, guter Start',
  'claude-opus-5-6': 'stärker, teurer',
  'claude-haiku-5-5': 'schnell und günstig',
};

const READS: { key: AiRead; label: string; help: string }[] = [
  { key: 'files', label: 'Bürodateien', help: 'Immer nur mit den NAS-Rechten der fragenden Person' },
  { key: 'laws', label: 'Gesetze von Bund und EU', help: 'Fedlex, EUR-Lex' },
  { key: 'vkf', label: 'VKF-Vorschriften', help: 'Frei lesbar, aber ohne Nutzungslizenz. Vorher klären.' },
];

export function AiPage() {
  const { data, error, setData } = useLoad(getAi);
  const [failure, setFailure] = useState<string | null>(null);

  /** Saves at once, like the switches in System › Funktionen. True when it worked. */
  async function save(change: AiInput): Promise<boolean> {
    setFailure(null);
    try {
      setData(await saveAi(change));
      return true;
    } catch (e) {
      setFailure((e as Error).message);
      return false;
    }
  }

  return (
    <>
      <AdminTabs />
      <ErrorBox message={error ?? failure} />
      {!data && !error && <Loading />}
      {data && (
        <>
          <section className="card fx-card" aria-labelledby="ai-who">
            <div className="ai-head">
              <h2 id="ai-who">Welche KI antwortet</h2>
              <span className="ai-help">Die Wahl entscheidet, wohin Textstellen aus dem Büro gehen.</span>
              <span style={{ flex: 1 }} />
              <span id="ai-on">KI-Antworten</span>
              <Switch on={data.enabled} labelledBy="ai-on" onChange={(enabled) => void save({ enabled })} />
            </div>
            <div className="ai-providers" role="radiogroup" aria-labelledby="ai-who">
              {PROVIDERS.map((p) => (
                <label key={p.key} className={p.key === data.provider ? 'ai-provider selected' : 'ai-provider'}>
                  <input type="radio" name="provider" checked={p.key === data.provider} onChange={() => void save({ provider: p.key })} />
                  <div>
                    <b>{p.name}</b> {p.standard && <span className="tag">Standard</span>}{p.test && <span className="tag">Zum Testen</span>}
                    <dl>
                      <dt>Rechenzentrum</dt><dd>{p.where}</dd>
                      <dt>Eure Daten</dt><dd>{p.data}</dd>
                    </dl>
                  </div>
                </label>
              ))}
            </div>
            {!data.outbound && (
              <div className="warn-note"><b>Kein Internet:</b> Verbindungen nach aussen sind auf diesem Server ausgeschaltet.</div>
            )}
            {PROVIDERS.find((p) => p.key === data.provider)?.test && (
              <div className="warn-note">
                <b>Zum Testen:</b> Fragen und Textstellen gehen in die USA, auch aus Kundendateien. Für den Alltag ist eine Schweizer KI gedacht.
              </div>
            )}
            <Access key={data.provider} state={data} save={save} />
            <div className="ai-stays">
              <span><b>Verlässt das Büro:</b> die Frage und die Textstellen für die Antwort, auch aus Kundendateien.</span>
              <span><b>Bleibt im Büro:</b> ganze Dateien, Ordner und der Index.</span>
            </div>
          </section>
          <section className="card fx-card ai-reads" aria-labelledby="ai-reads">
            <h2 id="ai-reads" className="fx-title">Was die KI lesen darf</h2>
            {READS.map((r) => (
              <div key={r.key} className="fx-row">
                <div className="fx-row-text">
                  <div id={`read-${r.key}`} className="fx-row-label">{r.label}</div>
                  <div className="fx-row-help">{r.help}</div>
                </div>
                <Switch on={data.reads[r.key]} labelledBy={`read-${r.key}`} onChange={(on) => void save({ reads: { [r.key]: on } })} />
              </div>
            ))}
            <div className="fx-row">
              <div className="fx-row-text">
                <div id="read-paid" className="fx-row-label">SIA und andere bezahlte Normen</div>
                <div className="fx-row-help">Gesperrt, bis die SIA schriftlich zustimmt. Sonst nur Nummer, Ausgabe und Link.</div>
              </div>
              <Switch on={false} labelledBy="read-paid" disabled />
            </div>
          </section>
        </>
      )}
    </>
  );
}

function Switch({ on, labelledBy, onChange, disabled }: {
  on: boolean; labelledBy: string; onChange?: (on: boolean) => void; disabled?: boolean;
}) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-labelledby={labelledBy} className="fx-switch" disabled={disabled}
      onClick={() => onChange?.(!on)}>
      <span className="knob" />
    </button>
  );
}

/** The office's access to the chosen provider: key, product number (Infomaniak), model, and a check. */
function Access({ state, save }: { state: AiState; save: (c: AiInput) => Promise<boolean> }) {
  const provider = PROVIDERS.find((p) => p.key === state.provider)!;
  const saved = state.has_key[state.provider];
  const [key, setKey] = useState('');
  const [product, setProduct] = useState(state.product_id);
  const [model, setModel] = useState(state.models[state.provider]);
  const suggested = state.suggested[state.provider];
  const [models, setModels] = useState<string[]>([]);
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setModel(state.models[state.provider]), [state]); // an emptied field goes back to the default model

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setCheck(null);
    const ok = await save({ model, ...(key.trim() ? { api_key: key.trim() } : {}), ...(state.needs_product[state.provider] ? { product_id: product } : {}) });
    if (ok) {
      setKey('');
      try {
        const r = await testAi();
        setCheck({ ok: r.ok, detail: r.detail });
        setModels(r.models);
      } catch (err) {
        setCheck({ ok: false, detail: (err as Error).message });
      }
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div className="admin-form-grid">
        <PasswordInput label="API-Schlüssel" value={key} onChange={(e) => setKey(e.currentTarget.value)} autoComplete="off"
          placeholder={saved ? 'Gespeichert, leer lassen' : ''} description={provider.help} inputWrapperOrder={['label', 'input', 'description']} />
        {state.needs_product[state.provider] && (
          <TextInput label="Produktnummer" value={product} onChange={(e) => setProduct(e.currentTarget.value)} inputMode="numeric" />
        )}
        <Autocomplete label="Modell" value={model} onChange={setModel} maxDropdownHeight={300}
          data={suggested.length ? [{ group: 'Vorschläge', items: suggested }, { group: 'Alle Modelle', items: models.filter((m) => !suggested.includes(m)) }] : models}
          renderOption={({ option }) => <span>{option.value}{MODELS[option.value] && <span className="ai-help"> · {MODELS[option.value]}</span>}</span>} />
      </div>
      <div className="admin-actions">
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Prüft …' : 'Speichern und prüfen'}</button>
        {saved && (
          <button type="button" className="danger-button" disabled={busy} onClick={() => void save({ api_key: '' })}>Schlüssel entfernen</button>
        )}
        <CheckLine result={check} />
      </div>
    </form>
  );
}
