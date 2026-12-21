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
| `image.py` | EXIF (date, camera, author, description, GPS) and OCR |
| `ifc.py` | IFC (STEP text): names and property values, no geometry |
| `dxf.py` | DXF plans with ezdxf: texts, attributes, dimension texts, layer names |
| `text.py` | txt, csv, md, xml, json, html with encoding detection |

## What each format gives

| Format | Pages | Notes |
| --- | --- | --- |
| PDF | `S. 1`, `S. 2`, ... | Pages with fewer than 25 characters count as scanned and are OCRed. Mixed PDFs only OCR the scanned pages. Password PDFs: error. PDFs that only forbid printing/copying are read. |
| Word (.docx, .docm) | `Dokument`, or `S. 1`... | Pages follow the page breaks Word saved. Text boxes, tables (`cell \| cell`), headers, footers, footnotes, comments. |
| Excel (.xlsx, .xlsm) | `Blatt <name>` | Cached values, not formulas. 1250.0 becomes 1250, dates 31.12.2026. |
| PowerPoint (.pptx) | `Folie 1`, ... | Text boxes, grouped shapes, tables, speaker notes. |
| Images (.jpg, .png, .tif) | `Bildinfo`, `Bild` (or `S. n` for multi-page TIFF) | EXIF as text ("Aufgenommen: 20.09.2025", "GPS: 47.0, 8.6"). OCR for text in the image; junk from photos is dropped. No face recognition. |
| IFC | `Modell` | `IfcSpace: 0.01 · Gruppenraum`, `IfcPropertySingleValue: FireRating · EI 30`, project, site, storeys, zones, materials, addresses, classifications. |
| DXF | `Modell`, `Layout <name>` | TEXT, MTEXT, block attributes, changed dimension texts, layer names. Damaged files are repaired where ezdxf can. |
| Text, CSV, HTML | `Text` | UTF-8, Windows-1252, UTF-16 (Excel "Unicode text"). HTML without tags. |
| .pln, .dwg, .doc, .xls, .heic, ... | none | Found by name and folder only. |

All text goes through `clean()`: decomposed umlauts from macOS become normal umlauts (NFC), ligatures (ﬁ) become
letters, soft hyphens go, and words split at a line end ("Brand-␤schutz") are joined.

## Errors and notes the office sees

| Case | Result |
| --- | --- |
| Empty file | note "Leere Datei" |
| Office lock file `~$Plan.docx`, macOS `._Plan.pdf`, `.DS_Store` | note, not an error |
| Password-protected PDF, Word, Excel, PowerPoint | error "... ist passwortgeschützt: nur Name und Ordner durchsuchbar" |
| Broken or half-copied file | error "... nicht lesbar: Datei ist beschädigt" |
| Scans with OCR off or Tesseract missing | text pages kept, note says scans are not searchable |
| OCR failed or timed out | text pages kept, note "Texterkennung fehlgeschlagen" |
| Very long text | cut at `max_chars`, note "nur der Anfang ist durchsuchbar" |

## Limits

| Setting | Where | Default |
| --- | --- | --- |
| File size for extraction / OCR | `DOSSRA_EXTRACT_MAX_MB`, `DOSSRA_OCR_MAX_MB` (indexer) | 200 MB |
| Text kept per file | `DOSSRA_MAX_TEXT_CHARS` | 2 million characters |
| Scanned pages OCRed per PDF | `pdf.OCR_MAX_PAGES` | 300 |
| OCR time | `ocr.OCR_SECONDS_BASE` + `OCR_SECONDS_PER_PAGE` × pages | 60 s + 20 s/page |
| CPU cores per OCR run | `ocr.OCR_JOBS` | 2 |
| Image size | `image.MAX_PIXELS` (refused), `OCR_MAX_PIXELS` (scaled down for OCR) | 200 MP, 12 MP |
| Unzipped Office file | `base.MAX_UNZIPPED_BYTES` | 1 GB |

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
DOSSRA_DEMO_DIR=../demo-data/out/ARDE-Demo uv run pytest tests/test_extract_demo.py   # whole demo share, ~2 min
```

`test_extract_demo.py` checks every file of the demo share against `expected_terms` in its manifest.

## Adding a format

1. Write `extract_<format>(data: bytes, ...) -> Extracted` in a new file next to the others (or in `office.py` for
   another Office format). Raise `ExtractError` with a German message for files that cannot be read.
2. Add the extension to `SUPPORTED` in `__init__.py` and a branch in `_dispatch()`.
3. Add tests to `tests/test_extract.py` that build a small file in the test, plus a broken one.
