# Architecture

Plain FastAPI + SQLAlchemy + Postgres, in the same style as Vigildex. No framework magic: routers call small module
functions, which use SQLAlchemy sessions directly.

## Code map (`backend/src/dossra/`)

| Folder | What it holds |
| --- | --- |
| `core/` | config, database, tables (`models.py`), sign-in (`auth.py`), secrets (`crypto.py`), audit, access rules (`access.py`), job queue (`jobs.py`, `joblog.py`, `queue.py`), scheduler (`scheduler.py`, `cron.py`) |
| `providers/` | the connector SDK (`sdk/`) and built-in connectors (`builtin/`: `smb.share`, `local.folder`) |
| `extract/` | text from PDF (with OCR), Word, Excel, PowerPoint, IFC, text and images, page by page ([extraction.md](extraction.md)) |
| `search/` | the Tantivy index (`index.py`), the query language (`query.py`), search with snippets (`service.py`) |
| `modules/` | the work: syncing and indexing (`indexing.py`), norms and alerts (`norms.py`), projects, tags ([tags.md](tags.md)), seed loader, housekeeping, privat mode (`home.py`, `zuhause.py`, [privat.md](privat.md)) |
| `geodata/` | public data from federal and canton sources as modules: catalogue, simap.ch fetcher, on/off and search ([data-modules.md](data-modules.md)) |
| `api/` | HTTP routers, one file per area; `deps.py` has the session and sign-in dependencies |
| `migrations/` | Alembic migrations for the tables in `core/models.py` ([migrations.md](migrations.md)) |
| `app.py` | builds the FastAPI app; starts the embedded workers and scheduler |
| `cli.py` | the `dossra` command |
| `core/licence.py`, `modules/licence.py` | licence keys: format, states, installing, the indexing gate ([licensing.md](licensing.md)) |

## How a file becomes searchable

1. The scheduler enqueues `sources.sync_all` every 15 minutes, which enqueues `sources.sync` per source.
2. `sources.sync` lists the source through its connector, stores new or changed files as `document` rows
   (status `pending`), and removes files that are gone.
3. `index.process_pending` takes 25 pending files, reads them through the connector `DOSSRA_INDEX_WORKERS` at a
   time (default 2), extracts text per page (OCR when a PDF has no text layer), stores the pages in
   `document_page`, and writes the whole batch to the Tantivy index with one commit.

A file whose size and modified time are unchanged since the last sync is not read again. A file that could not be
read is tried again when it changes, or once a day (`indexing.ERROR_RETRY`). The sync result and the source's status
line say how many files were new, changed and unchanged. To measure a full run on the demo share, see `tools/bench_indexing.py`.

Postgres is the source of truth. The index can always be rebuilt from it (`index.rebuild`), without reading the NAS.

## Jobs and schedules

Ported from Vigildex. A job is a row in `job`. Workers claim jobs with `FOR UPDATE SKIP LOCKED` and a lease;
`pg_notify` wakes them up. A handler is a plain function:

```python
@jobs.handler("norms.reindex")
def norms_reindex(ctx: JobContext) -> dict:
    return {"norms": reindex_norms()}
```

Raise `RetryLater(seconds)` to try again, `PermanentJobError` to give up. Per kind and `dedupe_key` at most one job
runs and one waits; later requests merge into the waiting one. Every job keeps a log (`job_log`) with steps and
progress for the Aufgaben page. Schedules live in `schedule` (cron lines in Swiss time); system schedules are listed
in `core/scheduler.py` (`SYSTEM_SCHEDULES`). One scheduler leads at a time (Postgres advisory lock). Everything about
jobs, how to add one and the Aufgaben page: [jobs.md](jobs.md).

## Permissions: rules that must hold

- A file is found only if one of its groups is in the person's `nas_groups`. Groups come from folder rules (longest
  path prefix wins) or the source's default groups. Empty groups mean nobody. `*` means everyone.
- Admins do not bypass this. An admin with no NAS groups finds no files.
- Member-only projects are hidden from non-members, and so are their files in project searches.
- A file someone may not see answers 404, never 403.
- Search results are checked against the database again before they are returned.

## Search language

`UND`/`AND`, `ODER`/`OR`, `NICHT`/`NOT`/`-`, "exact phrase", `prefix*`, `fuzzy~`, brackets, and fields
`projekt:`, `typ:`, `titel:`, `ordner:`, `datei:`, `inhalt:`, `jahr:`, `quelle:`. Bare words match German word forms,
other spellings (ae/ä, ss/ß) and compounds; quoted words are exact. Guide for the office and maintainer notes:
[search.md](search.md). Parser: `search/query.py`.

## Secrets

Connector passwords are sealed with AES-256-GCM (`core/crypto.py`), with the source id as associated data. They are
never returned by the API and never logged.

## Licence

Indexing needs a valid licence key in production; search never does. Keys are signed offline and checked against the
public keys in `data/licence_trust.json`. Details, states and how to issue keys: [licensing.md](licensing.md).
