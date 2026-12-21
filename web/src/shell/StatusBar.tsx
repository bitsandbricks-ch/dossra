/** The quiet line under every page: how many files are read, what is waiting, when the NAS was last read. */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { overview, type Overview } from '../api';
import { formatAgo, formatNumber } from '../format';

const REFRESH_MS = 60_000;

export function StatusBar() {
  const [data, setData] = useState<Overview | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () =>
      overview().then(
        (o) => alive && (setData(o), setFailed(false)),
        () => alive && setFailed(true),
      );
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
      <span>Dossra · by BitsAndBricks</span>
    </footer>
  );
}
