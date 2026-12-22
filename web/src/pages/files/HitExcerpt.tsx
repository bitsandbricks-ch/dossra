/**
 * One page of the text Dossra read, cut to the part around the first match: no scroll bar, the cut edges fade out
 * (board "Dateiansicht: Treffer und Metadaten", and the search side panel). Used by the file page in the "Treffer"
 * view and by the search side panel.
 */
import { Loader } from '@mantine/core';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { documentPage, type DocumentPageText } from '../../api';
import { markWords } from '../../format';
import { Parts } from '../search/Parts';

export function HitExcerpt({ docId, pageNo, words, className }: {
  docId: string;
  pageNo: number;
  words: string[];
  /** Extra class, e.g. "large" on the file page. */
  className?: string;
}) {
  const [text, setText] = useState<DocumentPageText | null>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const [cut, setCut] = useState({ top: false, bottom: false });

  useEffect(() => {
    let alive = true;
    setText(null);
    documentPage(docId, pageNo).then(
      (t) => alive && setText(t),
      () => alive && setText({ no: pageNo, label: null, text: '' }),
    );
    return () => {
      alive = false;
    };
  }, [docId, pageNo]);

  // Show the excerpt around the first match, and fade the edges where text is cut off.
  useLayoutEffect(() => {
    const el = sheet.current;
    if (!el) return;
    const mark = el.querySelector('mark');
    el.scrollTop = mark ? Math.max(0, (mark as HTMLElement).offsetTop - 48) : 0;
    setCut({ top: el.scrollTop > 0, bottom: el.scrollTop + el.clientHeight < el.scrollHeight - 1 });
  }, [text, words]);

  const classes = ['panel-page', className, cut.top && 'cut-top', cut.bottom && 'cut-bottom'].filter(Boolean).join(' ');
  return (
    <div ref={sheet} className={classes} aria-live="polite">
      {text === null ? (
        <Loader size="xs" color="dark" aria-label="Lädt" />
      ) : text.text ? (
        <Parts parts={markWords(text.text, words)} />
      ) : (
        <span style={{ color: 'var(--d-faint)' }}>Auf dieser Seite wurde kein Text gefunden.</span>
      )}
    </div>
  );
}
