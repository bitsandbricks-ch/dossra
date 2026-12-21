/**
 * The quiet line under every page: how many files are read, what is waiting, when the NAS was last read, and
 * whether indexing is paused because there is no valid licence key (docs/licensing.md).
 */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { overview, type Overview } from '../api';
import { isAdmin, useMe } from '../auth';
import { getLicence } from '../pages/licence/api';
import { formatAgo, formatNumber } from '../format';

const REFRESH_MS = 60_000;

export function StatusBar() {
  const [data, setData] = useState<Overview | null>(null);
  const [failed, setFailed] = useState(false);
  const [paused, setPaused] = useState(false);
  const me = useMe();

  useEffect(() => {
    let alive = true;
    const load = () =>
      overview().then(
        (o) => alive && (setData(o), setFailed(false)),
        () => alive && setFailed(true),
      );
      getLicence().then((l) => alive && setPaused(!l.indexing), () => undefined);
    load();
    const t = window.setInterval(load, REFRESH_MS);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  return (
    <footer className="statusbar">
      {failed && (
        <span>
          <span className="dot" style={{ background: 'var(--bnb-err, #b91c1c)' }} />
          Server nicht erreichbar
        </span>
      )}
      {paused && (
        <span className="statusbar-paused" title="Ohne gültigen Lizenzschlüssel werden keine neuen Dateien gelesen. Die Suche läuft weiter.">
          <span className="dot" style={{ background: '#b45309' }} />
          {isAdmin(me) ? <Link to="/admin/lizenz">Indexierung pausiert: keine gültige Lizenz</Link> : 'Indexierung pausiert: keine gültige Lizenz'}
        </span>
      )}
      {data && (
        <>
          <span title={`${formatNumber(data.indexed)} von ${formatNumber(data.files)} Dateien gelesen`}>
            <span className="dot" style={{ background: data.sources ? '#047857' : '#a1a1aa' }} />
            Index {formatNumber(data.indexed)} Dateien
          </span>
          {data.pending > 0 && <span>{formatNumber(data.pending)} in Warteschlange</span>}
          {data.errors > 0 && <span>{formatNumber(data.errors)} nicht lesbar</span>}
          <span>{data.last_sync ? `Stand ${formatAgo(data.last_sync)}` : 'Noch nicht gelesen'}</span>
          {data.alerts.length > 0 && <Link to="/meldungen">{data.alerts.length} offene Meldungen</Link>}
        </>
      )}
      <span style={{ flex: 1 }} />
      <svg width="70" height="12" viewBox="0 0 70 12" aria-hidden="true">
        <path d="M0 6h70" stroke="#18181b" />
        <path d="M0 3h17.5v6H0zM35 3h17.5v6H35z" fill="#18181b" />
        <path d="M17.5 3h17.5v6H17.5zM52.5 3H70v6H52.5z" fill="none" stroke="#18181b" />
      </svg>
      <span>Dossra · by BitsAndBricks</span>
    </footer>
  );
}
