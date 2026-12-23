/**
 * The facts about a file (board "Dateiansicht: Treffer und Metadaten"): three key figures, then groups of
 * label and value. Used on the file page (right column) and in the search side panel (two columns).
 *
 * The server reads the facts once when it reads the file (backend extract/meta.py lists the keys) and sends them as
 * `meta`. This file only decides labels, order and groups. A fact the file doesn't have is left out, never shown as "–".
 */
import { formatBytes, formatDate } from '../../format';
import type { FileDetails, FileMeta } from './api';

type Row = [label: string, value: string | null | undefined];
type Group = [title: string, rows: Row[]];

const n = (v: number | undefined) => (v === undefined ? undefined : v.toLocaleString('de-CH'));
const list = (v: string[] | undefined, max = 4) => (v?.length ? v.slice(0, max).join(', ') + (v.length > max ? ', …' : '') : undefined);
const plural = (v: number | undefined, one: string, many: string) => (v === undefined ? undefined : `${n(v)} ${v === 1 ? one : many}`);

export function textLayer(f: FileDetails): string {
  if (f.status !== 'indexed') return 'Noch keine';
  if (f.ocr) return 'Texterkennung';
  return 'Original';
}

/** Photos and videos are indexed by their metadata (camera, date, place, duration ...), not by text: OCR on a
 * photo only finds junk. A source can opt in to OCR for images, then it says so. */
export function mediaRead(f: FileDetails): string {
  if (f.status !== 'indexed') return 'Noch nicht';
  return f.ocr ? 'Metadaten und Texterkennung' : 'Metadaten';
}

/** "2:14" or "1:02:03" from seconds. */
export function duration(s: number): string {
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(Math.round(s % 60)).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

/** The three key figures at the top, by file type. `hits`: places found by the search in the file, if any. */
export function keyFigures(f: FileDetails, hits?: number): [string, string][] {
  const m: FileMeta = f.meta ?? {};
  const kind = f.preview.kind;
  const size: [string, string] = [formatBytes(f.size), f.ext.toUpperCase()];
  const pages: [string, string] | null = f.page_count && (kind === 'pdf' || kind === 'text')
    ? [n(m.slides ?? f.page_count)!, m.slides ? 'Folien' : f.page_count === 1 ? 'Seite' : 'Seiten'] : null;
  const third: [string, string] | null = hits !== undefined ? [n(hits)!, hits === 1 ? 'Treffer' : 'Treffer']
    : m.words ? [n(m.words)!, 'Wörter'] : null;
  if (kind === 'image') return [m.pixels ? [m.pixels, 'Pixel'] : null, size, m.taken ? [formatDate(m.taken), 'aufgenommen'] : null].filter(Boolean) as [string, string][];
  if (kind === 'video') {
    return [m.duration ? [duration(m.duration), 'Dauer'] : null, m.pixels ? [m.pixels, 'Pixel'] : null,
      m.taken ? [formatDate(m.taken), 'aufgenommen'] : size].filter(Boolean) as [string, string][];
  }
  if (kind === 'model') {
    return [m.schema ? [m.schema, 'Schema'] : null, m.storeys ? [n(m.storeys)!, 'Geschosse'] : null,
      m.elements ? [n(m.elements)!, 'Bauteile'] : size].filter(Boolean) as [string, string][];
  }
  if (kind === 'drawing') {
    return [m.layers ? [n(m.layers)!, 'Layer'] : null, m.units ? [m.units, 'Einheit'] : null, m.version ? [m.version, 'Version'] : size]
      .filter(Boolean) as [string, string][];
  }
  if (m.sender || m.subject) {
    return [m.attachments ? [n(m.attachments.length)!, m.attachments.length === 1 ? 'Anhang' : 'Anhänge'] : null,
      m.recipients ? [n(m.recipients.length)!, 'Empfänger'] : null, m.sent ? [formatDate(m.sent), 'gesendet'] : size]
      .filter(Boolean) as [string, string][];
  }
  if (m.files !== undefined) {
    return [[n(m.files)!, m.files === 1 ? 'Datei' : 'Dateien'], m.folders ? [n(m.folders)!, 'Ordner'] : null,
      m.unpacked_bytes !== undefined ? [formatBytes(m.unpacked_bytes), 'entpackt'] : size].filter(Boolean) as [string, string][];
  }
  if (m.columns) return [[n(m.rows ?? 0)!, 'Zeilen'], [n(m.columns)!, 'Spalten'], size];
  if (m.page_format && m.scale) return [[m.page_format.split(' ')[0], m.page_format.split(' ')[1] ?? ''], [m.scale, 'Massstab'], m.plan_index ? [m.plan_index, 'Index'] : size];
  if (m.sheets) return [[n(m.sheets.length)!, m.sheets.length === 1 ? 'Blatt' : 'Blätter'], m.rows ? [n(m.rows)!, 'Zeilen'] : size, third ?? size].filter(Boolean) as [string, string][];
  return [pages, size, third].filter(Boolean) as [string, string][];
}

/** The groups under the key figures. Rows without a value are dropped, then groups without rows. */
export function factGroups(f: FileDetails): Group[] {
  const m: FileMeta = f.meta ?? {};
  const media = f.preview.kind === 'image' || f.preview.kind === 'video';
  const groups: Group[] = [
    ['Datei', [
      ['Format', m.page_format],
      ['Plannummer', m.plan_number],
      ['Massstab', m.scale],
      ['Index', m.plan_index],
      ['Blätter', list(m.sheets)],
      ['Zeilen', n(m.rows)],
      ['Formeln', n(m.formulas)],
      ['Externe Verknüpfungen', n(m.external_links)],
      ['Folien', list(m.slide_titles, 3)],
      ['Notizen', plural(m.notes, 'Folie', 'Folien')],
      ['Kommentare', n(m.comments)],
      ['Änderungen verfolgt', m.tracked_changes ? 'ja' : undefined],
      ['Gelesen', media ? mediaRead(f) : undefined],
      ['Textebene', media ? undefined : textLayer(f)],
      ['Texterkennung', list(m.ocr_pages, 6)],
      ['Unsichere Seiten', list(m.uncertain_pages)],
      ['Sprache', m.language],
      ['Wörter', n(m.words)],
    ]],
    ['Modell', [
      ['Projekt', m.project],
      ['Gebäude', m.building],
      ['Bauteile', list(m.element_types, 5)],
      ['Räume', n(m.spaces)],
    ]],
    ['Zeichnung', [
      ['Layer', list(m.layer_names)],
      ['Blöcke', list(m.blocks)],
    ]],
    ['E-Mail', [
      ['Von', m.sender],
      ['An', list(m.recipients, 3)],
      ['Betreff', m.subject],
      ['Anhänge', list(m.attachments)],
    ]],
    ['Inhalt', [
      ['Dateien', n(m.files)],
      ['Ordner', n(m.folders)],
      ['Entpackt', m.unpacked_bytes !== undefined ? formatBytes(m.unpacked_bytes) : undefined],
      ['Enthält', list(m.contents)],
      ['Spalten', list(m.column_names)],
      ['Trennzeichen', m.delimiter],
      ['Kodierung', m.encoding],
    ]],
    ['Aufnahme', [
      ['Kamera', m.camera],
      ['Objektiv', m.lens],
      ['Belichtung', m.exposure],
      ['Dauer', m.duration ? duration(m.duration) : undefined],
      ['Ort (GPS)', m.gps],
    ]],
    ['Daten', [
      ['Erstellt', formatDate(m.created)],
      ['Aufgenommen', formatDate(m.taken)],
      ['Gesendet', formatDate(m.sent)],
      ['Geändert', formatDate(f.modified)],
      ['Von Dossra gelesen', formatDate(f.indexed_at)],
    ]],
    ['Herkunft', [
      ['Autor', m.author],
      ['Zuletzt gespeichert von', m.last_modified_by],
      ['Programm', m.program],
      ['Revision', m.revision],
    ]],
    ['Ablage', [
      ['Quelle', f.source?.name],
      ['Projekt', f.project ? `${f.project.number} ${f.project.name}` : undefined],
      ['Phase', f.project?.phase],
    ]],
    ['Zugriff', [['Sichtbar für', f.visible_to?.length ? f.visible_to.join(', ') : undefined]]],
    ['Duplikate', [['Gleiche Datei', f.copies ? `${f.copies} ${f.copies === 1 ? 'weitere Kopie' : 'weitere Kopien'} auf dem NAS` : undefined]]],
  ];
  return groups
    .map(([title, rows]) => [title, rows.filter(([, v]) => v !== undefined && v !== null && v !== '')] as Group)
    .filter(([, rows]) => rows.length > 0);
}

export function FileFacts({ file, hits, columns = 1 }: { file: FileDetails; hits?: number; columns?: 1 | 2 }) {
  return (
    <div className="facts-block">
      <div className="key-figures">
        {keyFigures(file, hits).map(([big, small], i) => (
          <div key={i} className="key-figure"><b>{big}</b><span>{small}</span></div>
        ))}
      </div>
      <div className={columns === 2 ? 'fact-groups two' : 'fact-groups'}>
        {factGroups(file).map(([title, rows]) => (
          <section key={title} className="fact-group" aria-label={title}>
            <div className="file-label">{title}</div>
            <dl>
              {rows.map(([label, value]) => (
                <div key={label} className="fact-row"><dt>{label}</dt><dd>{value}</dd></div>
              ))}
            </dl>
          </section>
        ))}
      </div>
    </div>
  );
}
