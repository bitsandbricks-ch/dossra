/**
 * The results as cards (spec board "Karten", Idee 2; the default view, "Liste" is ResultsTable.tsx).
 *
 * A file card: a small picture of the file, the title with its ending, the relevance meter (how many search words
 * the file has, at how many places), two lines of the best match, project, NAS path and the pages with matches.
 * Norms from the register (never norm text) and projects with matches sit among the files as slim cards.
 * Mouse and keyboard work as in the list: useResultNav.tsx.
 */
import { useState, type HTMLAttributes, type Ref } from 'react';
import { Link } from 'react-router-dom';
import { documentPage, type NormCard, type ProjectHitCard, type SearchHit } from '../../api';
import { snippetParts, trimToHit } from '../../format';
import { thumbUrl } from '../files/api';
import { PathCrumbs } from '../files/PathCrumbs';
import { Copies } from './Copies';
import { Parts } from './Parts';
import { mixRows, titleAfterCode } from './ResultsTable';
import { fileHref, stop, useResultNav } from './useResultNav';

const IMAGE_EXT = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'tif', 'tiff', 'heic'];
const MODEL_EXT = ['ifc', 'ifczip'];
const PLAN_EXT = ['dwg', 'dxf'];

/** The relevance meter: 1 to 3 bars and its words, e.g. "beide Begriffe · 12 Stellen". */
export function relevance(hit: Pick<SearchHit, 'words' | 'words_found' | 'places'>): { bars: number; label: string } {
  const w = hit.words ?? 0;
  const f = hit.words_found ?? 0;
  const places = hit.places ?? 1;
  const where = `${places} ${places === 1 ? 'Stelle' : 'Stellen'}`;
  if (w === 0) return { bars: 3, label: where }; // "*": nothing to weigh
  if (f === 0) return { bars: 1, label: 'Name oder Ordner passt' };
  const words = f === w ? (w === 1 ? 'Begriff gefunden' : w === 2 ? 'beide Begriffe' : 'alle Begriffe') : `${f} von ${w} Begriffen`;
  return { bars: Math.max(1, Math.round((3 * f) / w)), label: `${words} · ${where}` };
}

/** "4" -> "S. 4"; labels like "EG" stay. */
const pageLabel = (p: string) => (/^\d+$/.test(p) ? `S. ${p}` : p);

export function ResultCards({ hits, norms = [], projects = [], selectedId, onSelect, onMoreNorms, query, onClosePreview,
  onLoadMore, onProject }: {
  hits: SearchHit[];
  /** Norms from the register that match the query. Register only: never norm text. */
  norms?: NormCard[];
  /** Visible projects with matches; shown after the first files. */
  projects?: ProjectHitCard[];
  selectedId: string | null;
  onSelect: (hit: SearchHit) => void;
  onMoreNorms?: () => void;
  query: string;
  onClosePreview?: () => void;
  onLoadMore?: () => void;
  /** "Nur hier suchen" on a project card and in the menu. */
  onProject?: (projectId: string) => void;
}) {
  const { rows, hidden } = mixRows(norms, hits, projects);
  const { rowProps, overlays } = useResultNav({ rows, selectedId, onSelect, query, onClosePreview, onLoadMore, onProject });

  return (
    <div className="cards" role="list" aria-label="Treffer">
      {hidden > 0 && (
        <button type="button" className="filter-reset" style={{ alignSelf: 'flex-start', marginLeft: 0 }} onClick={onMoreNorms}>
          {hidden === 1 ? 'Eine weitere Norm' : `${hidden} weitere Normen`} im Register
        </button>
      )}
      {rows.map((row, at) => {
        if ('norm' in row) {
          return <NormResult key={`n${row.norm.id}`} norm={row.norm} {...rowProps(row, at)} />;
        }
        if ('project' in row) {
          return <ProjectResult key={`p${row.project.id}`} project={row.project} onProject={onProject} {...rowProps(row, at)} />;
        }
        const h = row.hit;
        return <FileResult key={h.id} hit={h} query={query} selected={h.id === selectedId} {...rowProps(row, at)} />;
      })}
      {overlays}
    </div>
  );
}

/** The longest number that fits the box in its normal size: "SN EN 1995-1-1", "VKF-BSR 15-15". */
const MAX_CODE = 16;

type CardProps = HTMLAttributes<HTMLElement> & { ref?: Ref<HTMLElement> };

function FileResult({ hit: h, query, selected, ...props }: { hit: SearchHit; query: string; selected: boolean } & CardProps) {
  const meter = relevance(h);
  // "Dokument" is the one page of a Word or text file: no page to name.
  const pages = [...new Set([h.page, ...h.pages].filter((p) => p && p !== 'Dokument') as string[])];
  const ext = h.ext.toLowerCase();
  const pills = pages.map(pageLabel);
  if (IMAGE_EXT.includes(ext)) pills.push('Bild');
  if (h.ocr) pills.push('OCR');
  return (
    <article role="listitem" className={selected ? 'card result-card selected' : 'card result-card'}
      aria-label={`${h.title || h.name}${h.project ? `, Projekt ${h.project.number}` : ''}`} {...props}>
      <Thumb hit={h} />
      <div className="card-main">
        <div className="card-head">
          <Link to={fileHref(h, query)} className="link-reset card-title" tabIndex={-1} {...stop}>{h.title || h.name}</Link>
          <span className="ext">{h.ext.toUpperCase()}</span>
          {h.text_searched === false && <span className="tag" title={h.text_note ?? undefined}>Nur Name durchsucht</span>}
          <span style={{ flex: 1 }} />
          <span className="meter" title={h.score === undefined ? 'Relevanz' : `Relevanz ${Math.round(h.score)} von 1000`}>
            <span className="meter-bars" aria-hidden>
              {[6, 9, 12].map((height, i) => <span key={height} style={{ height }} className={i < meter.bars ? 'on' : undefined} />)}
            </span>
            {meter.label}
          </span>
        </div>
        {h.snippet ? (
          <div className="card-snippet"><Parts parts={trimToHit(snippetParts(h.snippet))} /></div>
        ) : h.text_searched === false && h.text_note ? (
          <div className="card-snippet" style={{ color: 'var(--d-muted)' }}>{h.text_note}</div>
        ) : null}
        {h.project && (
          <div className="card-project"><span className="pnr">{h.project.number}</span>· {h.project.phase || h.project.name}</div>
        )}
        <div className="card-path"><PathCrumbs sourceId={h.source_id} sourceName={h.source} path={h.path} fileId={h.id} q={query} tabbable={false} /></div>
        {(pills.length > 0 || !!h.copies?.length) && (
          <div className="card-pills">
            {pills.map((p) => <span key={p} className="page-pill">{p}</span>)}
            <Copies hit={h} query={query} />
          </div>
        )}
      </div>
    </article>
  );
}

/** A small picture of the file: the image itself, a 3D cube, a plan, or a page with lines. */
/** The file as a small picture: its first page or the image itself; without one the first lines of its text, or a drawn icon. */
function Thumb({ hit }: { hit: SearchHit }) {
  const [broken, setBroken] = useState(false);
  const [text, setText] = useState('');
  const ext = hit.ext.toLowerCase();
  const drawn = MODEL_EXT.includes(ext) || PLAN_EXT.includes(ext);
  const image = IMAGE_EXT.includes(ext);
  if (!drawn && !broken) {
    const noPicture = () => {
      setBroken(true);
      if (!image && hit.text_searched !== false) documentPage(hit.id, 1).then((p) => setText(p.text.trim().slice(0, 700)), () => {});
    };
    return (
      <div className={image ? 'thumb thumb-photo' : 'thumb thumb-sheet'}>
        <img src={thumbUrl(hit.id)} alt="" loading="lazy" onError={noPicture} />
      </div>
    );
  }
  if (drawn) {
    return (
      <div className="thumb thumb-icon" aria-hidden>
        {MODEL_EXT.includes(ext) ? (
          <svg width="54" height="54" viewBox="0 0 54 54" fill="none" stroke="#1f3a5f" strokeWidth="1.4">
            <path d="M8 20l19-10 19 10v20L27 50 8 40z" /><path d="M8 20l19 10 19-10M27 30v20" />
          </svg>
        ) : (
          <svg width="54" height="54" viewBox="0 0 54 54" fill="none" stroke="#1f3a5f" strokeWidth="1.4">
            <rect x="8" y="8" width="38" height="38" /><path d="M8 26h20v20M28 8v10M36 26h10" />
          </svg>
        )}
      </div>
    );
  }
  if (text) return <div className="thumb thumb-page thumb-text" aria-hidden>{text}</div>;
  return (
    <div className="thumb thumb-page" aria-hidden>
      <div className="thumb-head" />
      {[70, 92, 85, 90, 60, 88, 80, 40].map((w, i) => <div key={i} className={i === 4 ? 'thumb-line hit' : 'thumb-line'} style={{ width: `${w}%` }} />)}
    </div>
  );
}

function NormResult({ norm, ...props }: { norm: NormCard } & CardProps) {
  return (
    <article role="listitem" className="card result-card slim" aria-label={`${norm.code}, Ausgabe ${norm.edition ?? 'unbekannt'}`} {...props}>
      <div className={norm.code.length > MAX_CODE ? 'slim-box norm name' : 'slim-box norm'} lang="de">{norm.code}</div>
      <div className="card-main">
        <div className="card-head">
          <Link to={`/normen/${norm.id}`} className="link-reset card-title" tabIndex={-1} {...stop}>
            {titleAfterCode(norm.code, norm.title) || norm.code}
          </Link>
          <span className="kind-tag norm">Norm</span>
          <span className="card-sub">
            {norm.edition ? `Ausgabe ${norm.edition}` : 'Ausgabe unbekannt'}
            {norm.status && norm.status !== 'gültig' ? ` · ${norm.status}` : ''}
          </span>
        </div>
        {norm.snippet ? (
          <>
            <div className="card-snippet"><Parts parts={trimToHit(snippetParts(norm.snippet))} /></div>
            <div className="card-sub">
              {norm.code}{norm.edition ? `:${norm.edition}` : ''}{norm.page ? `, ${norm.page}` : ''} · Volltext im Index
              {!norm.verified && ' · Ausgabe ungeprüft.'}
            </div>
          </>
        ) : (
          <div className="card-sub">
            Aus dem Normenregister, ohne Normtext.{norm.office_note ? ` ${norm.office_note}` : ''}
            {!norm.verified && ' Ausgabe ungeprüft.'}
          </div>
        )}
      </div>
      {norm.viewer_url && (
        <a href={norm.viewer_url} target="_blank" rel="noreferrer" className="card-link" tabIndex={-1} {...stop}>
          {norm.publisher === 'SIA' ? 'Im SIA-Viewer öffnen' : 'Beim Herausgeber öffnen'}
        </a>
      )}
    </article>
  );
}

function ProjectResult({ project, onProject, ...props }: { project: ProjectHitCard; onProject?: (id: string) => void } & CardProps) {
  return (
    <article role="listitem" className="card result-card slim" aria-label={`Projekt ${project.number} ${project.name}`} {...props}>
      <div className="slim-box project">{project.number}</div>
      <div className="card-main">
        <div className="card-head">
          <Link to={`/projekte/${project.id}`} className="link-reset card-title" tabIndex={-1} {...stop}>{project.name}</Link>
          <span className="kind-tag project">Projekt</span>
          <span className="card-sub">
            {project.phase ? `${project.phase} · ` : ''}{project.hits} Treffer
          </span>
        </div>
      </div>
      {onProject && (
        <button type="button" className="card-link link-button" tabIndex={-1} {...stop}
          onClick={(e) => { e.stopPropagation(); onProject(project.id); }}>
          Nur hier suchen
        </button>
      )}
    </article>
  );
}
