/**
 * Privat mode › Steuern: the Steuerordner in full, and the search behind each line, which the household can change
 * (two bank accounts: expect two statements). Reference only, never tax advice. docs/privat.md.
 */
import { NumberInput, TextInput } from '@mantine/core';
import { useEffect, useState } from 'react';
import { getTax, updateTaxItem, type TaxFolder, type TaxItem } from './api';
import { Card, TaxCard } from './StartPage';
import './home.css';

export function SteuernPage() {
  const [tax, setTax] = useState<TaxFolder | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    getTax().then(setTax, (e: Error) => setError(e.message));
  }, []);
  if (error) return <div className="notice error"><span className="label">Steuern</span><div>{error}</div></div>;
  if (!tax) return <div aria-busy="true" />;
  return (
    <div className="home-page">
      <TaxCard tax={tax} full />
      <Card title="So sucht Dossra">
        <div className="home-foot">
          Jede Zeile ist eine Suche im NAS, zusätzlich mit dem Steuerjahr {tax.year}. Ändere die Suche oder wie viele Belege
          du erwartest, zum Beispiel zwei Kontoauszüge bei zwei Konten.
        </div>
        {tax.items.map((it) => <ItemForm key={it.id} item={it} onSaved={setTax} />)}
      </Card>
    </div>
  );
}

function ItemForm({ item, onSaved }: { item: TaxItem; onSaved: (t: TaxFolder) => void }) {
  const [query, setQuery] = useState(item.query);
  const [expected, setExpected] = useState<number | string>(item.expected);
  const [error, setError] = useState<string | null>(null);
  const changed = query !== item.query || Number(expected) !== item.expected;
  const save = () => {
    setError(null);
    updateTaxItem(item.id, { label: item.label, detail: item.base_detail, query, expected: Number(expected) || 1 })
      .then(onSaved, (e: Error) => setError(e.message));
  };
  return (
    <div className="home-row" style={{ alignItems: 'flex-end', flexWrap: 'wrap' }}>
      <div style={{ width: 200 }}><b style={{ fontWeight: 500 }}>{item.label}</b><div className="home-row-sub">{item.found} gefunden</div></div>
      <TextInput label="Suche" value={query} onChange={(e) => setQuery(e.currentTarget.value)} className="mono" style={{ flex: 1, minWidth: 240 }} />
      <NumberInput label="Erwartet" min={1} max={20} value={expected} onChange={setExpected} allowDecimal={false} style={{ width: 96 }} />
      <button type="button" className="open-button" onClick={save} disabled={!changed} style={{ height: 36 }}>Speichern</button>
      {error && <div className="home-row-sub" style={{ color: '#b91c1c', width: '100%' }}>{error}</div>}
    </div>
  );
}
