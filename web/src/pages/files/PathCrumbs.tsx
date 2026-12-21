/**
 * A file's path as links (board "Idee 7b"): the source, then each folder. A click on a folder opens it in the
 * folder browser, with the file you came from marked. Used on result cards, in the side panel and on the file page.
 *
 * `variant="mono"` is the small path line under a result ("Demo / Projekte / 2205_… / datei.pdf"); "nav" is the
 * breadcrumb line above a page title ("Demo › Projekte › 2205_…").
 */
import type { MouseEvent } from 'react';
import { Link } from 'react-router-dom';
import { crumbs, folderHref, folderOf } from './folders';

export function PathCrumbs({ sourceId, sourceName, path, fileId, q, variant = 'mono', withFile = true, tabbable = true }: {
  sourceId: string | null | undefined;
  sourceName: string | null | undefined;
  /** The file's path below the source root, file name included. */
  path: string;
  fileId?: string;
  q?: string | null;
  variant?: 'mono' | 'nav';
  /** Show the file name at the end (not a link). */
  withFile?: boolean;
  /** False inside result cards and rows: Tab moves between results there, the menu has «Im Ordner anzeigen». */
  tabbable?: boolean;
}) {
  const sep = variant === 'nav' ? '›' : '/';
  const folders = crumbs(folderOf(path));
  const fileName = path.split('/').pop() ?? path;
  // Inside a clickable card: a folder link must not also select or open the card.
  const stop = (e: MouseEvent) => e.stopPropagation();
  const link = (name: string, at: string, key: string) =>
    sourceId ? (
      <Link key={key} to={folderHref(sourceId, at, { datei: fileId, q })} className="crumb" title={`Ordner «${name}» öffnen`} tabIndex={tabbable ? undefined : -1}
        onClick={stop} onDoubleClick={stop}>{name}</Link>
    ) : <span key={key}>{name}</span>;
  const items = [
    ...(sourceName ? [link(sourceName, '', 'src')] : []),
    ...folders.map((f) => link(f.name, f.path, f.path)),
  ];
  return (
    <nav aria-label="Pfad" className={`crumbs crumbs-${variant}`}>
      {items.map((item, i) => (
        <span key={i} className="crumb-part">{i > 0 && <span className="crumb-sep" aria-hidden>{sep}</span>}{item}</span>
      ))}
      {withFile && <span className="crumb-part">{items.length > 0 && <span className="crumb-sep" aria-hidden>{sep}</span>}<span className="crumb-file">{fileName}</span></span>}
    </nav>
  );
}
