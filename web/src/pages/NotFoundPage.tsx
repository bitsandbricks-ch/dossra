import { Link } from 'react-router-dom';
import { useSearchPath } from '../shell/nav';

export function NotFoundPage() {
  const searchPath = useSearchPath();
  return (
    <div className="notice">
      <span className="label">Nicht gefunden</span>
      <div>Diese Seite gibt es nicht, oder sie ist für dein Konto gesperrt.</div>
      <Link to={searchPath}>Zur Suche</Link>
    </div>
  );
}
