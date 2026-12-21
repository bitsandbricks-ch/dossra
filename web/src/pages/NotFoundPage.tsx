import { Link } from 'react-router-dom';

export function NotFoundPage() {
  return (
    <div className="notice">
      <span className="label">Nicht gefunden</span>
      <div>Diese Seite gibt es nicht, oder sie ist für dein Konto gesperrt.</div>
      <Link to="/">Zur Suche</Link>
    </div>
  );
}
