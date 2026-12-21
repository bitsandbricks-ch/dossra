/** Small pieces shared by the norm and alert pages: the status tag, the register notice and the page head. */
import type { ReactNode } from 'react';
import './register.css';

/** "gültig" in Waldgrün; "ersetzt" and "zurückgezogen" in the warning colour; "Entwurf" plain. */
export function NormStatus({ status }: { status: string }) {
  const warn = status === 'ersetzt' || status === 'zurückgezogen';
  const cls = warn ? 'tag warn' : status === 'gültig' ? 'tag' : 'tag plain';
  return (
    <span className={cls} style={{ whiteSpace: 'nowrap' }}>
      {status}
    </span>
  );
}

/** Shown on every edition nobody in the office has checked yet (same words as on the search page). */
export const UNVERIFIED_TEXT = 'Ausgabe ungeprüft: noch nicht mit dem Katalog des Herausgebers verglichen.';

/** Says what the register is and is not. Shown on the list and on every norm. */
export function RegisterNotice() {
  return (
    <div className="warn-note">
      <b>Register, kein Normtext.</b> Dossra führt Nummer, Ausgabe, Status und eure eigenen Notizen. Massgebend ist die
      Norm selbst: öffne sie im Viewer des Herausgebers oder im Büroexemplar. Eine Hilfe für die Recherche, keine
      Konformitätsprüfung.
    </div>
  );
}

/** Page title block used by the norm and alert pages. */
export function PageHead({ label, title, children }: { label: string; title: string; children?: ReactNode }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, flexWrap: 'wrap' }}>
      <div>
        <span className="label">{label}</span>
        <h1 className="head-title">{title}</h1>
      </div>
      {children && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{children}</div>}
    </div>
  );
}
