# File details page and viewer

`/dateien/<id>?q=<words>&wort=<words>&seite=<page>` (`q` = the office search you came from, `wort` = the search in this
file, which starts with `q` and never changes it) shows one file: the in-app viewer in the middle, search inside the file on the
left, and the file's details on the right. The search page links here with the search words and the page of the best
hit (`fileHref()` in `web/src/pages/files/api.ts`), so the file opens at the hit with the words marked.
Design: board "Dateiansicht mit Viewer" on the Dossra mock canvas.

## What it shows

| Part | What it does |
| --- | --- |
| Header | back to the results, project and folder, file name, "Pfad kopieren" (the smb:// address, else the path), "Im Finder öffnen" (when the source has an `open_url`); see "Opening on the NAS" below |
| Left | a search field for this file, "2 / 6 Stellen" with up and down, the pages with hits and a snippet each, and the table of contents of the PDF |
| Middle | PDFs in pdf.js with a selectable text layer, zoom and page counter. All matches are tinted Planblau, the current one Waldgrün. Word, Excel and PowerPoint are shown as a PDF that LibreOffice made. Images in a viewer (fitted, click or + to zoom). Videos (mp4, m4v, mov, webm) in the browser's player. Images, videos and IFC models have no search card: the viewer gets the room (Mike). IFC models in 3D (see below), with no text view. DXF plans as a drawing (SVG) with zoom. Anything else (DWG, TIFF, text) as the text Dossra read, page by page |
| Right | three key figures for the kind of file (pages, hits, page format for a PDF; camera, taken, size for a photo ...), then the facts in groups (Datei, Zeichnung, Inhalt, Aufnahme, Herkunft, Ablage, Zugriff, Duplikate), the element clicked in the 3D view with its property sets, download, the project link. Empty rows are left out. Built by `FileFacts.tsx`, also used in the search side panel (two columns there) |

### Treffer or Ganzes Dokument

After a search a PDF or text file opens in **Treffer** view: only the part of the page around the current hit, with no
scroll bar, "Seite 3 · Treffer 2 von 6" above it, and "← Vorheriger" / "Nächster Treffer →" below. "Ganzes Dokument"
switches to the full viewer at the same page (also "Ganze Seite ansehen"). Without a search, or with no hits, the full
viewer shows. The excerpt is `HitExcerpt.tsx`, shared with the search side panel.

### Facts (`document.meta`)

The facts come from the extractors (`backend/src/dossra/extract/meta.py` lists every key) and are stored per file in
`document.meta`, so the page doesn't read the NAS for them. `visible_to` (the NAS groups, "alle" for everyone) and
`copies` (other files with the same content that this person may see) are worked out per request.
Files indexed before facts existed are read again by the job `index.read_facts` ("Angaben zu älteren Dateien lesen"):
only the facts, no OCR, the search index stays as it is. It runs after indexing or hashing finishes. When an extractor
learns new facts, raise `FACTS_VERSION` in `meta.py` and the job reads the files again.

The search card only shows once Dossra has read text from the file (`searchable` in the details). Before that, or
when a scan had no text for OCR to read, the card says why ("Im Text noch nicht durchsucht.", "Kein Text gefunden.",
"Nicht durchsuchbar.") instead of a search that can only find nothing.

Search inside the file runs on the server over the text Dossra read (`document_page`), so it also finds words in scans
that only have OCR text and no text layer in the PDF. pdf.js then marks the same words in the pages. When pdf.js finds
nothing (a scan), the up and down buttons step through the pages from the server's list instead.

## API (`backend/src/dossra/api/files.py`)

| Call | Answer |
| --- | --- |
| `GET /api/files/{id}` | details, project, reading status, and `preview.kind` (`pdf`, `model`, `drawing`, `image`, `video`, `text`) |
| `GET /api/files/{id}/search?q=` | `terms`, `matches`, and `pages` with `no`, `label`, `count`, `snippet` (escaped, match in `<b>`) |
| `GET /api/files/{id}/preview` | the PDF, the converted PDF, the image, the DXF drawn as SVG, the IFC file itself (for the 3D view), or the video (range requests, so the player can jump), `inline`, with `Content-Security-Policy: sandbox` |
| `GET /api/files/{id}/thumb` | the small picture on a result card (WebP): first page of a PDF, or the image; 404 when there is none |
| `GET /api/files/{id}/download` | the original file as a download; written to the audit trail (`file.download`) |

Rules that hold for every call: the NAS groups decide (admins do not bypass them), and a file someone may not see
answers 404, never 403. Preview and download are read through the source with Dossra's read-only account. The
project is only named when the person may see the project (member-only projects stay hidden).

The details also carry the file's `tags`; changing them: [tags.md](tags.md).

## Small pictures on result cards

`GET /api/files/{id}/thumb` draws the first page of a PDF or a smaller copy of an image. It runs in its own process
(`python -m dossra.thumbnail`, 20-second limit, two at a time), so a broken file cannot stop the server. The picture is
cached in `DATA_DIR/previews/<id>-<mtime>-<size>.webp` until the file changes; an empty file there means it could not be
drawn. Files over 100 MB get none.

An Office file gets its picture once somebody has opened its preview. Until then, and for text files, the card shows the
first lines of the text. 3D models, plans in DWG or DXF, and videos keep a drawn icon.

## Office preview

`modules/files.py` runs `soffice --headless --convert-to pdf` in a temporary folder with its own profile, one file at a
time, with a 2-minute limit. The PDF is cached in `DATA_DIR/previews/<id>-<mtime>-<size>.pdf` and made again when the
file changes; older copies of the same file are removed. The first view of an Office file takes a few seconds.
Without LibreOffice installed (e.g. in development), Office files fall back to the text view.

The Docker image installs `libreoffice-writer-nogui`, `-calc-nogui` and `-impress-nogui` plus the Carlito and Caladea
fonts (same metrics as Calibri and Cambria, so page breaks stay close to Word's).

Limits: preview reads files up to `DOSSRA_EXTRACT_MAX_MB` (default 200 MB); downloads up to 500 MB
(`DOWNLOAD_MAX_MB` in `modules/files.py`). Bigger files answer with a German message to open them in the Finder.

## Cleaning up previews

`DATA_DIR/previews` holds the converted PDFs, drawings, small pictures and video copies. The nightly
`housekeeping.prune` (3:15) deletes those of files Dossra no longer knows, so content the office deleted does not stay on
the server. A file deleted on the NAS counts once a sync has noticed it (a paused source is not synced); a removed
source counts at once. The job's result says how many were removed (`previews`).

## Opening on the NAS

`openOnNas.ts` picks the main button by the person's system:

| System | Button | What it does |
| --- | --- | --- |
| macOS | "Im Finder öffnen" | opens the `smb://` link; the Finder connects to the share |
| Windows | "Pfad für Explorer kopieren" | copies `\\nas\Projekte\...` to paste into the Explorer address bar. Browsers refuse to open network paths from a web page, so a direct link is not possible |
| Other (Linux, iPad) | "Pfad kopieren" only | copies the `smb://` address (or the path when the source has no `open_url`) |

## Videos

Browsers play mp4/mov (H.264, HEVC on Macs) and webm themselves. To let the player jump without reading the whole
file from the NAS each time, the first view copies the video to `DATA_DIR/previews/` (up to 500 MB, replaced when the
file changes) and serves it with HTTP range requests. mkv and avi only show their details (duration, size, codec).

## IFC in 3D

`IfcViewer.tsx` loads the IFC file in the browser with web-ifc (wasm, single thread) and draws it with three.js.
Nothing is converted on the server. Rooms (IfcSpace) are drawn see-through. Opened from a search (`?q=`), it marks every
element whose name, type, description or property values contain the words: hits are light Planblau, everything else
turns see-through. The search side panel shows the same 3D view for IFC files instead of their text. Drag to rotate, right-drag
to pan, scroll to zoom, click an element to see its property sets on the right. "Alles zeigen" frames the whole model.
web-ifc and three.js are loaded only when an IFC file is opened (`ifctools.ts`).

web-ifc notes, in case you update it: `StreamAllMeshes` leaves out IfcSpace, so rooms are streamed again with
`StreamAllMeshesWithTypes`; vertex data is interleaved (x y z nx ny nz); `flatTransformation` is a column-major 4x4
matrix already in metres; some `delete()` methods are missing at runtime, so they are called with `?.()`.

## DXF plans

`dxf_to_svg()` in `modules/files.py` draws the model space with ezdxf (black on white, line weights halved) and caches
the SVG like the Office PDFs (`DATA_DIR/previews/<id>-<mtime>-<size>.svg`). The text of a DXF (TEXT, MTEXT, attributes,
dimension texts, layer names) is indexed by `extract/dxf.py`, so plans are found by room names and title blocks.
DWG is not read yet (backlog): Autodesk's format is closed and needs the ODA converter.

## Code

- `backend/src/dossra/api/files.py`: the four calls and the permission check
- `backend/src/dossra/modules/files.py`: project of a file, search inside a file, preview kind, LibreOffice conversion
- `web/src/pages/files/`: `FilePage.tsx` (the page), `FileFacts.tsx` (key figures and facts), `HitExcerpt.tsx` (the part of a page around a hit), `PdfViewer.tsx` (pdf.js), `IfcViewer.tsx` (3D), `TextPages.tsx` (text view),
  `api.ts`, `files.css`, `pdfjs.ts` (loads pdf.js only when a file is opened), `routes.tsx`
- Tests: `backend/tests/test_files.py`, `backend/tests/test_extract_meta.py`, `backend/tests/test_extract_dxf.py`, `backend/tests/test_files_api.py` (needs `DOSSRA_TEST_DATABASE_URL`, and
  LibreOffice for the Word test), `web/src/pages/files/FilePage.test.tsx`

pdf.js (Apache-2.0, Mozilla) is used unmodified from the `pdfjs-dist` package. It runs PDFs without scripts.
web-ifc (MPL-2.0), three.js (MIT) and ezdxf (MIT) are used unmodified.
