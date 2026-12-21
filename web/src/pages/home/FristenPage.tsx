/** Privat mode › Fristen: passport, contracts, insurance notice dates and warranties, entered by hand. docs/privat.md. */
import { Select, TextInput } from '@mantine/core';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { addDeadline, deleteDeadline, getDeadlines, type Deadline, type DeadlineKind } from './api';
import { Card, DEADLINE_ICON } from './StartPage';
import './home.css';

const KINDS: { value: DeadlineKind; label: string }[] = [
  { value: 'ausweis', label: 'Ausweis (läuft ab)' },
  { value: 'vertrag', label: 'Vertrag (kündbar bis)' },
  { value: 'versicherung', label: 'Versicherung (Kündigung bis)' },
  { value: 'garantie', label: 'Garantie (bis)' },
];

export function FristenPage() {
  const [list, setList] = useState<Deadline[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => getDeadlines().then(setList, (e: Error) => setError(e.message)), []);
  useEffect(() => {
    void load();
  }, [load]);

  const [kind, setKind] = useState<DeadlineKind>('vertrag');
  const [title, setTitle] = useState('');
  const [due, setDue] = useState('');
  const [note, setNote] = useState('');
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    addDeadline({ kind, title, due, note: note || null }).then(() => {
      setTitle('');
      setDue('');
      setNote('');
      return load();
    }, (err: Error) => setError(err.message));
  };

  return (
    <div className="home-page">
      <Card title="Fristen">
        {list?.length === 0 && <div className="home-empty">Noch keine Fristen eingetragen.</div>}
        {list?.map((d) => (
          <div className="home-row" key={d.id}>
            <span className="home-ico" aria-hidden>{DEADLINE_ICON[d.kind]}</span>
            <div className="home-row-text">
              <div className="home-row-title">{d.title}</div>
              <div className="home-row-sub">{d.detail}</div>
            </div>
            <span className="home-row-right">{d.until}</span>
            <button type="button" className="filter-reset" style={{ marginLeft: 8 }} aria-label={`${d.title} löschen`}
              onClick={() => deleteDeadline(d.id).then(load)}>Löschen</button>
          </div>
        ))}
      </Card>
      <Card title="Frist eintragen">
        <form className="home-form" onSubmit={submit}>
          <Select label="Art" data={KINDS} value={kind} onChange={(v) => v && setKind(v as DeadlineKind)} allowDeselect={false} style={{ width: 240 }} />
          <TextInput label="Was" placeholder="Pass, Handyabo, Hausrat …" value={title} onChange={(e) => setTitle(e.currentTarget.value)} required style={{ flex: 1, minWidth: 180 }} />
          <TextInput label="Datum" type="date" value={due} onChange={(e) => setDue(e.currentTarget.value)} required style={{ width: 160 }} />
          <TextInput label="Notiz" placeholder="Quittung + Anleitung" value={note} onChange={(e) => setNote(e.currentTarget.value)} style={{ width: 200 }} />
          <button type="submit" className="primary-button">Eintragen</button>
        </form>
        {error && <div className="home-row-sub" style={{ color: '#b91c1c' }}>{error}</div>}
      </Card>
    </div>
  );
}
