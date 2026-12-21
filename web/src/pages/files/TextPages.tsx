/**
 * The text Dossra read from a file, page by page, with the search words marked. Used for files the browser
 * cannot show (IFC, TIFF, text) and for Office files when LibreOffice is not installed on the server.
 */
import { useEffect, useRef, useState } from 'react';
import { ApiError, get } from '../../api';
import { pageText, type PageText } from './api';

interface PageInfo {
  no: number;
  label: string | null;
  chars: number;
}

export function TextPages({ id, name, terms, current, onCount }: {
  id: string;
  name: string;
  terms: string[];
  /** Page to scroll to. */
  current: number;
  onCount: (pages: number) => void;
}) {
  const [pages, setPages] = useState<PageText[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refs = useRef<Record<number, HTMLDivElement | null>>({});

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const info = await get<{ pages: PageInfo[] }>(`/api/documents/${encodeURIComponent(id)}`);
        const texts = await Promise.all(info.pages.slice(0, 200).map((p) => pageText(id, p.no)));
        if (!alive) return;
        setPages(texts);
        onCount(texts.length);
      } catch (e) {
        if (alive) setError(e instanceof ApiError && e.status === 404 ? 'Kein gelesener Text vorhanden.' : 'Der Text konnte nicht geladen werden.');
      }
    })();
    return () => {
      alive = false;
    };
    // onCount is a setter from the page; load once per file.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    refs.current[current]?.scrollIntoView?.({ block: 'start', behavior: 'smooth' });
  }, [current, pages]);

  if (error) return <div className="text-stage"><div className="text-sheet">{error}</div></div>;
  if (!pages) return <div className="text-stage"><div className="text-sheet">Text wird geladen …</div></div>;
  if (!pages.length) return <div className="text-stage"><div className="text-sheet">In dieser Datei wurde kein Text gefunden.</div></div>;

  return (
    <div className="text-stage">
      {pages.map((p) => (
        <div key={p.no} ref={(el) => { refs.current[p.no] = el; }} className={'text-sheet' + (p.no === current ? ' on' : '')}>
          <div className="sheet-head">
            <span>{name}</span>
            <span>{p.label && !/^\d+$/.test(p.label) ? p.label : `Seite ${p.no}`}</span>
          </div>
          {markTerms(p.text, terms).map((part, i) => (part.hit ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>))}
        </div>
      ))}
    </div>
  );
}

/** Splits text into plain parts and matches of the terms (case-insensitive), for React text without HTML. */
export function markTerms(text: string, terms: string[]): { text: string; hit: boolean }[] {
  const clean = terms.filter((t) => t.length >= 2);
  if (!clean.length) return [{ text, hit: false }];
  const escaped = [...clean].sort((a, b) => b.length - a.length).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const re = new RegExp(`(${escaped.join('|')})`, 'gi');
  return text.split(re).filter(Boolean).map((s) => ({ text: s, hit: clean.some((t) => t.toLowerCase() === s.toLowerCase()) }));
}
