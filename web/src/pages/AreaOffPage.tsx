import { Link } from 'react-router-dom';
import { isAdmin, useOptionalUser } from '../auth';
import { areaText, useFeatures, type AreaKey } from '../features';

/** A page whose area is switched off under System › Funktionen. Its data is still there. */
export function AreaOffPage({ area }: { area: AreaKey }) {
  const features = useFeatures();
  const user = useOptionalUser();
  const name = areaText(features.labels).find((a) => a.key === area)?.label ?? area;
  return (
    <div className="notice">
      <span className="label">Ausgeschaltet</span>
      <div>«{name}» ist in diesem Büro ausgeschaltet. Die Daten sind noch da: wieder einschalten genügt.</div>
      {isAdmin(user) ? <Link to="/admin/funktionen">System › Funktionen</Link> : <Link to="/">Zur Suche</Link>}
    </div>
  );
}
