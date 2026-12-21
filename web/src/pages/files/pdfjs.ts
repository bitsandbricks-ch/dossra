/**
 * Loads pdf.js (Mozilla, Apache 2.0) only when a file is opened, so the rest of the app stays small.
 * pdf_viewer.mjs reads the core library from globalThis.pdfjsLib, so the core is loaded and set first.
 */
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import 'pdfjs-dist/web/pdf_viewer.css';

type Core = typeof import('pdfjs-dist');
type Viewer = typeof import('pdfjs-dist/web/pdf_viewer.mjs');

let loading: Promise<{ core: Core; viewer: Viewer }> | null = null;

export function loadPdfjs(): Promise<{ core: Core; viewer: Viewer }> {
  loading ??= (async () => {
    const core = await import('pdfjs-dist');
    core.GlobalWorkerOptions.workerSrc = workerUrl;
    (globalThis as unknown as { pdfjsLib: Core }).pdfjsLib = core;
    const viewer = await import('pdfjs-dist/web/pdf_viewer.mjs');
    return { core, viewer };
  })();
  return loading;
}
