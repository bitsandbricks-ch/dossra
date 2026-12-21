# File details page and viewer

`/dateien/<id>?q=<words>&seite=<page>` shows one file: the in-app viewer in the middle, search inside the file on the
left, and the file's details on the right. The search page links here with the search words and the page of the best
hit (`fileHref()` in `web/src/pages/files/api.ts`), so the file opens at the hit with the words marked.
Design: board "Dateiansicht mit Viewer" on the Dossra mock canvas.

## What it shows

| Part | What it does |
| --- | --- |
| Header | back to the results, project and folder, file name, "Pfad kopieren" (the smb:// address, else the path), "Im Finder öffnen" (when the source has an `open_url`) |
| Left | a search field for this file, "2 / 6 Stellen" with up and down, the pages with hits and a snippet each, and the table of contents of the PDF |
| Middle | PDFs in pdf.js with a selectable text layer, zoom and page counter. All matches are tinted Planblau, the current one Waldgrün. Word, Excel and PowerPoint are shown as a PDF that LibreOffice made. Images as they are. Anything else (IFC, TIFF, text) as the text Dossra read, page by page |
| Right | type and pages, size, changed, read on, project phase, text layer (original or OCR), the full path, download, the project link |

Search inside the file runs on the server over the text Dossra read (`document_page`), so it also finds words in scans
that only have OCR text and no text layer in the PDF. pdf.js then marks the same words in the pages. When pdf.js finds
nothing (a scan), the up and down buttons step through the pages from the server's list instead.

## API (`backend/src/dossra/api/files.py`)

| Call | Answer |
| --- | --- |
| `GET /api/files/{id}` | details, project, reading status, and `preview.kind` (`pdf`, `image`, `text`) |
| `GET /api/files/{id}/search?q=` | `terms`, `matches`, and `pages` with `no`, `label`, `count`, `snippet` (escaped, match in `<b>`) |
| `GET /api/files/{id}/preview` | the PDF, the converted PDF, or the image, `inline`, with `Content-Security-Policy: sandbox` |
| `GET /api/files/{id}/download` | the original file as a download; written to the audit trail (`file.download`) |

Rules that hold for every call: the NAS groups decide (admins do not bypass them), and a file someone may not see
answers 404, never 403. Preview and download are read through the source with Dossra's read-only account. The
project is only named when the person may see the project (member-only projects stay hidden).

## Office preview

`modules/files.py` runs `soffice --headless --convert-to pdf` in a temporary folder with its own profile, one file at a
time, with a 2-minute limit. The PDF is cached in `DATA_DIR/previews/<id>-<mtime>-<size>.pdf` and made again when the
file changes; older copies of the same file are removed. The first view of an Office file takes a few seconds.
Without LibreOffice installed (e.g. in development), Office files fall back to the text view.

The Docker image installs `libreoffice-writer-nogui`, `-calc-nogui` and `-impress-nogui` plus the Carlito and Caladea
fonts (same metrics as Calibri and Cambria, so page breaks stay close to Word's).

Limits: preview reads files up to `DOSSRA_EXTRACT_MAX_MB` (default 200 MB); downloads up to 500 MB
(`DOWNLOAD_MAX_MB` in `modules/files.py`). Bigger files answer with a German message to open them in the Finder.

## Code

- `backend/src/dossra/api/files.py`: the four calls and the permission check
- `backend/src/dossra/modules/files.py`: project of a file, search inside a file, preview kind, LibreOffice conversion
- `web/src/pages/files/`: `FilePage.tsx` (the page), `PdfViewer.tsx` (pdf.js), `TextPages.tsx` (text view),
  `api.ts`, `files.css`, `pdfjs.ts` (loads pdf.js only when a file is opened), `routes.tsx`
- Tests: `backend/tests/test_files.py`, `backend/tests/test_files_api.py` (needs `DOSSRA_TEST_DATABASE_URL`, and
  LibreOffice for the Word test), `web/src/pages/files/FilePage.test.tsx`

pdf.js (Apache-2.0, Mozilla) is used unmodified from the `pdfjs-dist` package. It runs PDFs without scripts.
