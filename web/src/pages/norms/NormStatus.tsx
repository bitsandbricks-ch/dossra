/** Small pieces shared by the norm and alert pages: the status tag, the register notice and the page head. */
import type { ReactNode } from 'react';

/** "gültig" in Waldgrün; "ersetzt" and "zurückgezogen" in the warning colour; "Entwurf" plain. */
export function NormStatus({ status }: { status: string }) {
  const warn = status === 'ersetzt' || status === 'zurückgezogen';
  const style = warn
    ? { borderColor: '#8a5700', color: '#8a5700' }
    : status === 'gültig'
      ? undefined
      : { borderColor: 'var(--d-line)', color: 'var(--d-muted)' };
  return (
    <span className="tag" style={style}>
      {status}
    </span>
  );
}

/** Says what the register is and is not. Shown on the list and on every norm. */
export function RegisterNotice() {
  return (
    <div className="warn-note" style={{ fontSize: 13 }}>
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
        <h1 style={{ margin: 0, fontSize: 32, fontWeight: 600, letterSpacing: '-0.02em', lineHeight: 1.2 }}>{title}</h1>
      </div>
      {children && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{children}</div>}
    </div>
  );
}
