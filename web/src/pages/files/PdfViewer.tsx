/**
 * The PDF viewer: pdf.js pages with a selectable text layer, find with highlighted matches, zoom and page jumps.
 * Used for PDFs and for Word, Excel and PowerPoint files that the server turned into a PDF.
 *
 * The page talks to it through a ref (find, next, previous, go to page, zoom) and hears back through callbacks
 * (current page, number of matches, the table of contents).
 */
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import type { PDFFindController, PDFLinkService, PDFViewer as PdfJsViewer } from 'pdfjs-dist/web/pdf_viewer.mjs';
import { loadPdfjs } from './pdfjs';

export interface OutlineItem {
  title: string;
  dest: string | unknown[] | null;
}

export interface PdfViewerHandle {
  /** Mark every match of these words (from the server's search) and jump to the first. [] clears the marks. */
  find(terms: string[]): void;
  next(): void;
  previous(): void;
  goToPage(no: number): void;
  goToOutline(item: OutlineItem): void;
  zoom(step: 1 | -1): void;
}

export interface PdfViewerProps {
  url: string;
  /** Page to show first (1-based). */
  initialPage?: number | null;
  /** Words to mark when the file has loaded. */
  initialTerms?: string[];
  onPage?: (no: number, of: number) => void;
  onMatches?: (current: number, total: number) => void;
  onOutline?: (items: OutlineItem[]) => void;
  onScale?: (percent: number) => void;
}

const ZOOM_STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3];

export const PdfViewer = forwardRef<PdfViewerHandle, PdfViewerProps>(function PdfViewer(
  { url, initialPage, initialTerms, onPage, onMatches, onOutline, onScale },
  ref,
) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<PdfJsViewer | null>(null);
  const linkRef = useRef<PDFLinkService | null>(null);
  const findRef = useRef<PDFFindController | null>(null);
  const busRef = useRef<{ dispatch: (name: string, data: object) => void } | null>(null);
  const queryRef = useRef<string[]>(initialTerms ?? []);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // Callbacks change on every render of the page; keep the latest without restarting pdf.js.
  const cb = useRef({ onPage, onMatches, onOutline, onScale });
  cb.current = { onPage, onMatches, onOutline, onScale };

  useEffect(() => {
    let cancelled = false;
    let destroy: (() => void) | null = null;
    setError(null);
    setLoading(true);
    (async () => {
      const { core, viewer: v } = await loadPdfjs();
      if (cancelled || !containerRef.current) return;
      const eventBus = new v.EventBus();
      const linkService = new v.PDFLinkService({ eventBus });
      const findController = new v.PDFFindController({ eventBus, linkService });
      const viewer = new v.PDFViewer({ container: containerRef.current, eventBus, linkService, findController });
      linkService.setViewer(viewer);
      viewerRef.current = viewer;
      linkRef.current = linkService;
      findRef.current = findController;
      busRef.current = eventBus;

      eventBus.on('pagesinit', () => {
        viewer.currentScaleValue = 'page-width';
        if (initialPage && initialPage >= 1 && initialPage <= viewer.pagesCount) viewer.currentPageNumber = initialPage;
        if (queryRef.current.length) dispatchFind(eventBus, queryRef.current, '');
      });
      eventBus.on('pagechanging', (e: { pageNumber: number }) => cb.current.onPage?.(e.pageNumber, viewer.pagesCount));
      eventBus.on('scalechanging', (e: { scale: number }) => cb.current.onScale?.(Math.round(e.scale * 100)));
      const onCount = (e: { matchesCount: { current: number; total: number } }) =>
        cb.current.onMatches?.(e.matchesCount.current, e.matchesCount.total);
      eventBus.on('updatefindmatchescount', onCount);
      eventBus.on('updatefindcontrolstate', onCount);

      // credentials: the session cookie goes along (same origin). No scripts from PDFs are run.
      const task = core.getDocument({ url, withCredentials: true });
      destroy = () => void task.destroy();
      try {
        const doc = await task.promise;
        if (cancelled) return;
        viewer.setDocument(doc);
        linkService.setDocument(doc, null);
        setLoading(false);
        cb.current.onPage?.(1, doc.numPages);
        const outline = await doc.getOutline();
        if (!cancelled) cb.current.onOutline?.((outline ?? []).map((o) => ({ title: o.title, dest: o.dest })));
      } catch (e) {
        if (cancelled) return;
        setLoading(false);
        setError(e instanceof Error && /404|Missing/.test(e.message)
          ? 'Die Vorschau ist nicht verfügbar. Lade die Datei herunter oder öffne sie im Finder.'
          : 'Die Vorschau konnte nicht geladen werden. Lade die Datei herunter oder öffne sie im Finder.');
      }
    })();
    return () => {
      cancelled = true;
      destroy?.();
      viewerRef.current = null;
    };
    // initialPage is only for the first view of this file.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url]);

  useImperativeHandle(ref, () => ({
    find(terms: string[]) {
      queryRef.current = terms;
      if (busRef.current) dispatchFind(busRef.current, terms, '');
    },
    next() {
      if (busRef.current && queryRef.current.length) dispatchFind(busRef.current, queryRef.current, 'again', false);
    },
    previous() {
      if (busRef.current && queryRef.current.length) dispatchFind(busRef.current, queryRef.current, 'again', true);
    },
    goToPage(no: number) {
      const v = viewerRef.current;
      if (v && no >= 1 && no <= v.pagesCount) v.currentPageNumber = no;
    },
    goToOutline(item: OutlineItem) {
      if (item.dest && linkRef.current) void linkRef.current.goToDestination(item.dest as string);
    },
    zoom(step: 1 | -1) {
      const v = viewerRef.current;
      if (!v) return;
      const now = v.currentScale;
      const nextScale = step > 0 ? ZOOM_STEPS.find((z) => z > now + 0.01) : [...ZOOM_STEPS].reverse().find((z) => z < now - 0.01);
      if (nextScale) v.currentScale = nextScale;
    },
  }), []);

  return (
    <div className="pdf-stage">
      {loading && !error && <div className="pdf-message">Vorschau wird geladen …</div>}
      {error && <div className="pdf-message">{error}</div>}
      <div ref={containerRef} className="pdf-scroll" tabIndex={0} aria-label="Vorschau der Datei">
        <div className="pdfViewer" />
      </div>
    </div>
  );
});

function dispatchFind(bus: { dispatch: (name: string, data: object) => void }, query: string[], type: '' | 'again', previous = false) {
  bus.dispatch('find', {
    source: null,
    type,
    query,
    caseSensitive: false,
    entireWord: false,
    highlightAll: true,
    findPrevious: previous,
    matchDiacritics: false,
  });
}
