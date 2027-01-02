# Doppelte Dateien

System › Doppelte Dateien (`/admin/doppelte`, board "Idee 11") lists files whose **content is identical**, whatever
they are called and wherever they are. It shows the original, the copies, and how much space the copies take.

**Dossra never deletes anything.** The page only shows. The office decides on the NAS.

## How it works

- Each file gets a SHA-256 hash of its content in `document.sha256`.
  - `index.process_pending` hashes the bytes it already reads for the text.
  - Files it doesn't read for text (DWG, PLN, ZIP, videos, files over `DOSSRA_EXTRACT_MAX_MB`) are read once more
    through the connector's `sha256()` (in 1 MB pieces for SMB and local folders), up to `DOSSRA_HASH_MAX_MB`
    (default 4096). Larger or unreadable files get `NO_HASH` (`""`) and never show up as duplicates.
  - A changed file (size or date) loses its hash and gets a new one when it is read again.
- Files indexed before this feature have no hash. After `index.process_pending` runs with nothing left to read, it
  starts `index.hash_missing`, which hashes 200 files per run and queues itself again until all are done. The page
  shows how many are missing and has "Jetzt nachrechnen" to start it at once.
- Empty files (0 bytes) are left out: they all have the same hash.

## The page

- Groups = files with the same hash, two or more. The **original** is the oldest file (modification time; on a tie
  the shorter path). The others are copies. "belegt doppelt" = size × (copies).
- Totals: groups, extra files, space taken twice, and share of the archive (all files the person can see).
- Filters (in the URL): `quelle`, `groesse` (MB), `typ`, `projekt` (a group shows if one of its files is in that
  source or project folder), `sort` = `platz` (default) | `anzahl` | `name`, `anzahl` = groups loaded.
- "Liste als Excel" downloads a CSV (semicolons, UTF-8 with BOM): one row per file, original first.

## Permissions

Like everywhere: an admin sees only the files their NAS groups allow. A copy they can't see is not listed and not
counted; a group with only one visible file doesn't appear.

## In search

Search shows identical files once, the oldest matching file, with "4 Kopien" for the others
([search.md](search.md), "Identical files"). A copy the person can't see is not listed and not counted there either.

## API

| Call | What |
|---|---|
| `GET /api/admin/duplicates?source=&min_mb=&typ=pdf,dwg&projekt=&sort=&limit=&offset=` | totals, groups, filter options, `missing_hash` |
| `GET /api/admin/duplicates.csv` (same filters) | the list for Excel |
| `POST /api/admin/duplicates/hash` | queue `index.hash_missing` now |

Code: `backend/src/dossra/api/admin_duplicates.py`, `modules/duplicates.py` (shared with search), `modules/indexing.py` (`file_hash`, `hash_missing`),
`web/src/pages/admin/DuplicatesPage.tsx`. Tests: `backend/tests/test_duplicates.py`, `AdminPages.test.tsx`.
