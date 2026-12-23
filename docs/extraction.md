# Extraction and OCR

`backend/src/dossra/extract/` turns a file's bytes into text, page by page, so that every hit can be cited as
"S. 4", "Folie 3" or "Blatt Kosten". The indexer calls one function:

```python
from dossra.extract import extract, ExtractError

ex = extract(data, "pdf", path="Projekte/2503/Baugesuch.pdf", ocr=True, languages="deu+fra+ita+eng",
             max_chars=2_000_000)
ex.pages      # [Page(label="S. 1", text="..."), ...]
ex.title      # from the file's metadata, None if missing or junk ("Microsoft Word - Dokument1")
ex.ocr_used   # True if any text came from OCR
ex.note       # German hint for admins, e.g. "Gescannte Seiten ohne Texterkennung (Tesseract fehlt)"
```

`extract()` never raises anything but `ExtractError`. Its message is German and is shown to admins as is, for
example "PDF ist passwortgeschützt: nur Name und Ordner durchsuchbar". Any other exception from a library is turned
into `ExtractError("Datei nicht lesbar (...)")`, so one odd file never stops indexing.

## Files

| File | What it reads |
| --- | --- |
| `__init__.py` | `extract()`, the lists of extensions (`SUPPORTED`, `NAME_ONLY`), `is_junk_file()` |
| `base.py` | `Page`, `Extracted`, `ExtractError`, `clean()` (text normalisation), `limit()`, safe zip opening |
| `pdf.py` | PDF text layer with pypdf; scanned pages go to OCR |
| `ocr.py` | OCRmyPDF for PDFs, Tesseract for images, noise filter |
| `office.py` | Word (straight from the XML), Excel (openpyxl), PowerPoint (python-pptx) |
| `image.py` | EXIF (date, camera, lens, author, description, GPS), IPTC (title, caption, keywords, place), pixel size; OCR only if the source opts in |
| `video.py` | Video metadata with `ffprobe`: duration, resolution, frame rate, codecs, date, camera, GPS, title tags |
| `audio.py` | Music and audiobook tags with `ffprobe`: title, album, artist, genre, year, track, duration |
| `ifc.py` | IFC (STEP text): names and property values, no geometry |
| `dxf.py` | DXF plans with ezdxf: texts, attributes, dimension texts, layer names |
| `text.py` | txt, csv, md, xml, json, html with encoding detection |
| `filetype.py` | what a file really is, from its first 8 KB (libmagic, as the Linux `file` command; signatures and a text check without it) |

## File type from the content

The extension is only a hint. `modules/indexing.py` reads the start of every file (the whole file for types Dossra
reads) and `filetype.resolve()` decides how to read it:

- Text is text, whatever the name: a log without an extension or a `.bak` with text in it is read as text.
- A PDF, Office file or image with a wrong or missing extension is read as what it is, with a note when the
  extension was wrong ("Endung .txt, Inhalt ist PDF: als PDF gelesen").
- A file whose content does not fit its extension and cannot be read (a binary `.txt`, a `.pdf` that is a ZIP)
  gets the status `error` with the reason ("Endung .pdf passt nicht zum Inhalt (ZIP-Archiv)"). Errors are the
  "Probleme" in the source browser.

libmagic comes from the `libmagic1` system package (Docker image and CI install it) and the `python-magic` package.
Without libmagic the built-in signatures (PDF, ZIP/Office, old Office, JPEG, PNG, TIFF, MP4) and the text check
(no NUL bytes, UTF-8 or Windows text) are used.

Files are read in this order, quick ones first, newest first within each: name only (nothing to read),
plain text, Office/IFC/DXF, PDF, images and videos (`indexing.read_order()`).

## What each format gives

| Format | Pages | Notes |
| --- | --- | --- |
| PDF | `S. 1`, `S. 2`, ... | Pages with fewer than 25 characters count as scanned and are OCRed. Mixed PDFs only OCR the scanned pages. Password PDFs: error. PDFs that only forbid printing/copying are read. |
| Word (.docx, .docm) | `Dokument`, or `S. 1`... | Pages follow the page breaks Word saved. Text boxes, tables (`cell \| cell`), headers, footers, footnotes, comments. |
| Excel (.xlsx, .xlsm) | `Blatt <name>` | Cached values, not formulas. 1250.0 becomes 1250, dates 31.12.2026. |
| PowerPoint (.pptx) | `Folie 1`, ... | Text boxes, grouped shapes, tables, speaker notes. |
| Images (.jpg, .png, .tif) | `Bildinfo`, `Bild` (or `S. n` for multi-page TIFF) | EXIF and IPTC as text ("Aufgenommen: 20.09.2025", "GPS: 47.0, 8.6", "Objektiv: ...", "Stichwörter: Holzbau, Fassade", "Ort: Schwyz", "Grösse: 4032 x 3024 Pixel"). **No OCR by default**: OCR on photos finds junk ("ae"). A source can opt in with "Text in Bildern erkennen (OCR)" (`source.ocr_images`); then `Bild` holds the recognised text and junk is dropped. Switching it re-reads that source's images. The side panel shows "Gelesen: Metadaten". No face recognition. |
| Videos (.mp4, .m4v, .mov, .mkv, .avi) | `Videoinfo` | Metadata only, see [Videos](#videos). No speech-to-text, no image analysis. |
| Music, audiobooks (.mp3, .m4a, .m4b, .aac, .flac, .ogg, .opus, .wav, .aiff, .wma) | `Audioinfo` | Tags only, read at both ends like videos. Off by default: System › Funktionen › Musik und Hörbücher. |
| IFC | `Modell` | `IfcSpace: 0.01 · Gruppenraum`, `IfcPropertySingleValue: FireRating · EI 30`, project, site, storeys, zones, materials, addresses, classifications. |
| DXF | `Modell`, `Layout <name>` | TEXT, MTEXT, block attributes, changed dimension texts, layer names. Damaged files are repaired where ezdxf can. |
| Text, CSV, HTML | `Text` | UTF-8, Windows-1252, UTF-16 (Excel "Unicode text"). HTML without tags. |
| E-mail (.eml) | `E-Mail` | Sender, recipients, subject, date, attachment names, then the text (plain, else HTML without tags). Attachments are not read. |
| ZIP | `Inhalt` | The names of the files inside, one per line. Only the table of contents is read, nothing is unpacked. |
| .pln, .dwg, .doc, .xls, .msg, .heic, ... | none | Found by name and folder only. HEIC needs a decoder with a GPL/LGPL licence (libheif), so it waits. |

All text goes through `clean()`: decomposed umlauts from macOS become normal umlauts (NFC), ligatures (ﬁ) become
letters, soft hyphens go, and words split at a line end ("Brand-␤schutz") are joined.

## Facts for the details panel

Besides text, an extractor may fill `Extracted.meta` with short facts that the file page and the search side panel
show. `extract/meta.py` lists every key; the main ones:

| Format | Facts |
| --- | --- |
| PDF | author, program, created, page format ("A4 hoch", "A1 quer", else "420 × 900 mm") |
| Plans (PDF in a large format or with a plan number) | plan number, scale, index (from the title block on page 1) |
| Word | author, last saved by, revision, program, comments, tracked changes |
| Excel | sheets, rows, formulas, external links |
| PowerPoint | slides, slides with notes, slide titles |
| Photos | camera, lens, exposure, taken, GPS, pixels (dropped when photo metadata is switched off) |
| Scans | pages read with OCR, and "unsichere Seiten": OCR pages where less than half the text looks like words |
| IFC | schema, program (from the file header), project, building, storeys, spaces, building elements by kind ("Wände 214") |
| DXF | version, units, layers, named blocks, plan number, scale and index from the title block |
| Videos | duration, pixels, taken, camera, GPS |
| E-mail | sender, recipients, subject, sent, attachments |
| ZIP | files, folders, unpacked size, top folders with their file counts |
| CSV | rows, columns, column names, delimiter, encoding |
| Everything with text | language (de, fr, it, en, by common words), word count |

Facts are short and never replace the text. Raise `FACTS_VERSION` in `meta.py` when an extractor learns new ones,
so the job `index.read_facts` reads older files again (see docs/files.md). That job reads without OCR, so it
keeps the OCR facts an earlier full read found.

## Errors and notes the office sees

| Case | Result |
| --- | --- |
| Empty file | note "Leere Datei" |
| Extension does not match the content | read as the real type with a note, or error with the reason |
| Type Dossra does not read (DWG, PLN, ZIP, ...) | note "Nur Dateiname und Ordner durchsuchbar" |
| Office lock file `~$Plan.docx`, macOS `._Plan.pdf`, `.DS_Store` | note, not an error |
| Password-protected PDF, Word, Excel, PowerPoint | error "... ist passwortgeschützt: nur Name und Ordner durchsuchbar" |
| Broken or half-copied file | error "... nicht lesbar: Datei ist beschädigt" |
| Scans with OCR off or Tesseract missing | text pages kept, note says scans are not searchable |
| OCR failed or timed out | text pages kept, note "Texterkennung fehlgeschlagen" |
| Very long text | cut at `max_chars`, note "nur der Anfang ist durchsuchbar" |
| Video, ffprobe missing | note "Video ohne Metadaten (ffprobe fehlt)" |
| Video ffprobe cannot read (broken, half-copied, index bigger than 16 MB) | error "Video nicht lesbar: ..." |

## Limits

| Setting | Where | Default |
| --- | --- | --- |
| File size for extraction / OCR | `DOSSRA_EXTRACT_MAX_MB`, `DOSSRA_OCR_MAX_MB` (indexer) | 200 MB |
| Text kept per file | `DOSSRA_MAX_TEXT_CHARS` | 2 million characters |
| Scanned pages OCRed per PDF | `pdf.OCR_MAX_PAGES` | 300 |
| OCR time | `ocr.OCR_SECONDS_BASE` + `OCR_SECONDS_PER_PAGE` × pages | 60 s + 20 s/page |
| CPU cores per OCR run | `ocr.OCR_JOBS` | 2 |
| Files read and OCRed at the same time | `DOSSRA_INDEX_WORKERS` | 2 |
| Image size | `image.MAX_PIXELS` (refused), `OCR_MAX_PIXELS` (scaled down for OCR) | 200 MP, 12 MP |
| Video bytes read | `video.VIDEO_READ_BYTES` from the start and from the end; no file size limit | 16 MB + 16 MB |
| ffprobe time | `video.FFPROBE_SECONDS` | 60 s |
| Unzipped Office file | `base.MAX_UNZIPPED_BYTES` | 1 GB |

## Videos

Videos can be many GB, so the indexer never reads them whole. `FileSource.read_ends(ref, size, n)` returns the first
and the last 16 MB (or the whole file if it is up to 32 MB). `extract_video()` writes both parts into a sparse
temporary file of the real size and runs `ffprobe -show_format -show_streams` on it. That works because MP4/MOV keep
their index (`moov`) at the start or the end and MKV/AVI keep their headers at the start. Providers that cannot seek
fall back to `read_file`, so their videos over 32 MB stay name-only.

The `Videoinfo` page looks like this:

```
Dauer: 1:02:03
Auflösung: 2160 x 3840 (4K) Hochformat
Bildrate: 29.97 fps
Videoformat: H.265 (HEVC)
Ton: AAC
Aufgenommen: 15.01.2025 14:00
Kamera: Apple iPhone 15 Pro
GPS: 46.993000, 8.605000
Titel: Begehung Dach
```

- Resolution is shown as the video is played: phone videos stored landscape with a 90° rotation become `Hochformat`.
  Names: HD (720), Full HD (1080), QHD (1440), 4K (2160), 8K.
- Recording date: Apple's `com.apple.quicktime.creationdate` keeps the phone's local time; `creation_time` is UTC and
  is shown in Swiss time. Dates before 1990 (camera clock not set) are left out.
- Camera: Apple (`com.apple.quicktime.make/model`), Android (`com.android.manufacturer/model`), `make/model`.
- GPS: ISO 6709 positions from iPhones, Android phones and drones (`+46.9930+008.6050+435.000/`).
- Text tags: title, description, comment, artist/author, copyright, keywords.

`ffprobe` comes with the `ffmpeg` package (in the Docker image; `apt install ffmpeg` / `brew install ffmpeg` for
development). Without it videos are found by name only.

## OCR

OCR needs `tesseract` with the language packs (`deu`, `fra`, `ita`, `eng`, and `osd` for page rotation),
`ghostscript` and `ocrmypdf`. On Ubuntu/Debian: `apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-fra
tesseract-ocr-ita ghostscript`; `ocrmypdf` comes with `uv sync`. When the `ocrmypdf` command is not on the PATH, the
Python package is used instead.

The NAS file is never changed. OCRmyPDF runs on a temporary copy with `--output-type none` and writes only a text
sidecar; scanned pages are rotated and deskewed first. Making searchable PDF copies is a later feature.

## Tests

```sh
cd backend
uv run pytest tests/test_extract.py           # all formats, no OCR needed, ~1 s
uv run pytest tests/test_extract_ocr.py       # OCR; skipped without tesseract + deu, ~15 s
uv run pytest tests/test_extract_video.py     # videos made with ffmpeg in the test; skipped without ffmpeg, ~2 s
DOSSRA_DEMO_DIR=../demo-data/out/ARDE-Demo uv run pytest tests/test_extract_demo.py   # whole demo share, ~2 min
```

`test_extract_demo.py` checks every file of the demo share against `expected_terms` in its manifest.

## Adding a format

1. Write `extract_<format>(data: bytes, ...) -> Extracted` in a new file next to the others (or in `office.py` for
   another Office format). Raise `ExtractError` with a German message for files that cannot be read.
2. Add the extension to `SUPPORTED` in `__init__.py` and a branch in `_dispatch()`.
3. Add tests to `tests/test_extract.py` that build a small file in the test, plus a broken one.

## Switched off under System › Funktionen

Each content switch (see [features.md](features.md)) decides whether a file type is read. A file whose switch is off
is found by name and folder only, with the note "Inhalt ausgeschaltet (System › Funktionen): nur Name und Ordner
durchsuchbar". With "Fotos" off but OCR on, images are still read for text; only the `Bildinfo` page is dropped.
