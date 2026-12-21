/**
 * Planschild: a norm from the register drawn as a plan title block. Register only: number, edition,
 * status and the office's own note, plus a link to the publisher's viewer. Never norm text (SIA licence).
 */
import type { NormCard as Norm } from '../../api';

export function NormCard({ norm }: { norm: Norm }) {
  return (
    <section className="schild fade" aria-label={`${norm.code}, Ausgabe ${norm.edition ?? 'unbekannt'}`}>
      <div className="schild-grid">
        <div>
          <div className="label">Norm</div>
          <div className="norm-code">{norm.code}</div>
        </div>
        <div>
          <div className="label">Ausgabe</div>
          <div className="value mono">{norm.edition || '–'}</div>
        </div>
        <div>
          <div className="label">Herausgeber</div>
          <div className="value">{norm.publisher || '–'}</div>
        </div>
        <div>
          <div className="label">Status</div>
          <div className="value" style={norm.status === 'gültig' ? undefined : { color: '#8a5700', fontWeight: 600 }}>
            {norm.status}
          </div>
        </div>
      </div>
      <div className="schild-body">
        <div className="schild-title">{norm.title}</div>
        {!norm.verified && (
          <div className="warn-note">
            <b>Ausgabe ungeprüft.</b> Nummer und Ausgabe sind noch nicht mit dem Katalog des Herausgebers verglichen.
          </div>
        )}
        {norm.office_note && (
          <div>
            <div className="label">Notiz des Büros</div>
            <div>{norm.office_note}</div>
          </div>
        )}
        {norm.sections.length > 0 && (
          <div>
            <div className="label">Ziffern</div>
            {norm.sections.map((s) => (
              <div key={s.ziffer} style={{ display: 'flex', gap: 8 }}>
                <span className="mono" style={{ color: 'var(--d-planblau)' }}>{s.ziffer}</span>
                <span>{[s.titel, s.notiz].filter(Boolean).join(' – ')}</span>
              </div>
            ))}
          </div>
        )}
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', borderTop: '1px solid var(--d-line-soft)', paddingTop: 8 }}>
          <span className="label" style={{ fontSize: 10 }}>Nur Verweis</span>
          {norm.viewer_url ? (
            <a href={norm.viewer_url} target="_blank" rel="noreferrer">
              Volltext im {norm.publisher === 'SIA' ? 'SIA-Viewer' : 'Viewer'} öffnen
            </a>
          ) : (
            <span style={{ color: 'var(--d-faint)' }}>Kein Viewer-Link</span>
          )}
        </div>
      </div>
    </section>
  );
}
