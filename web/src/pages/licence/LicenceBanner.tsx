/**
 * The licence banner above every page: "Testinstallation" on a lab install, and warnings when the licence is missing,
 * ends soon or has ended. Admins get a link to System › Lizenz. Shows nothing when all is well.
 */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { isAdmin, useMe } from '../../auth';
import { getLicence, type LicenceInfo } from './api';

export function LicenceBanner() {
  const me = useMe();
  const [info, setInfo] = useState<LicenceInfo | null>(null);
  useEffect(() => {
    getLicence().then(setInfo, () => setInfo(null)); // never block the page over the banner
  }, []);
  if (!info || info.warnings.length === 0) return null;
  return (
    <div className={'licence-banner' + (info.indexing ? '' : ' paused')} role="status">
      {info.warnings.map((w) => (
        <span key={w}>{w}</span>
      ))}
      {isAdmin(me) && !(info.lab && info.warnings.length === 1) && <Link to="/admin/lizenz">Lizenz verwalten</Link>}
    </div>
  );
}
