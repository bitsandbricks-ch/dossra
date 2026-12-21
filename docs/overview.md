# System › Übersicht: "Was liegt auf meinem NAS?"

Board "Idee 13" in the mock. Page `/admin`, API `GET /api/admin/overview?quelle=<source id>`
(`backend/src/dossra/api/admin_overview.py`, web `web/src/pages/admin/AdminHome.tsx`).

## Where the numbers come from

Only from the index (tables `document` and `document_page`). Dossra does not ask the NAS, so the page is fast and
shows what Dossra has found, not the free space on the disks.

| Tile | How it is counted |
|---|---|
| Size, files | sum of `document.size`, number of documents |
| Ordner | folders that hold at least one file |
| im Index | documents read (`indexed` or `error`; an unreadable file is still found by name) / all documents |
| letzte 30 Tage | files whose modification time is in the last 30 days, and the type with the most bytes |
| Platz nach Art | file endings grouped in `KINDS` (Fotos, Videos, Archive, Dokumente, Musik, Pläne und 3D, Andere) |
| Neu pro Jahr | bytes by year of the modification time (Swiss time), last 15 years; older files count in the first bar |
| Grösste Ordner | the first two folder levels (`Fotos/2019`), largest 5; the source name is added when there are several |
| Fotos mit Ort | photos whose extracted text has a `GPS:` line (written by the image extractor from EXIF) |
| Gelesene Seiten | `page_count` of read files, and of those read with OCR |
| Doppelt belegt | same sum as System › Doppelte Dateien (SHA-256 groups, size × copies) |
| Lange unverändert | files not changed for 3 years |

To add a file ending to a type, add it to `KINDS` in `admin_overview.py`; the page and the search link follow.

## Rules

- Only files the viewer's NAS groups allow are counted, like everywhere else. Two admins can see different totals.
- A click on a type, format or year opens the search for exactly those files (`typ:(jpg ODER png)`, `jahr:2025`).
- The source menu ("Alle Datenquellen") is kept in the address as `?quelle=`.

Tests: `backend/tests/test_overview.py` (needs `DOSSRA_TEST_DATABASE_URL`), `web/src/pages/admin/AdminPages.test.tsx`.
