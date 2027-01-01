# Dossra

File and norm search for Swiss architecture offices. Self-hosted: the office's files and the search index stay in
the office. First pilot: a 15-person office with Macs and a Synology NAS.

Dossra is a research aid, not a compliance check. Every hit names the document, page and edition, and an empty
result says "nicht gefunden".

## What runs

Two containers: `dossra` (API, web UI, job workers, scheduler, search index) and `db` (Postgres).
Nothing is mounted from the NAS: Dossra connects to shares with its own SMB client, and new sources are added in the
admin screen at runtime.

## Run with Docker

```sh
cp .env.example .env    # set POSTGRES_PASSWORD and the first admin
docker compose up -d    # pulls ghcr.io/bitsandbricks-ch/dossra and postgres:19
```

Synology steps, updates and backups: [docs/install.md](docs/install.md).

## Develop

Needs Python 3.13, [uv](https://docs.astral.sh/uv/), Postgres 19, for OCR `tesseract` (deu, fra, ita, eng),
`ghostscript` and `ocrmypdf`, and for video metadata `ffprobe` (`ffmpeg` package).

```sh
cd backend
uv sync
createdb dossra   # or: CREATE USER dossra PASSWORD 'dossra'; CREATE DATABASE dossra OWNER dossra;
export DOSSRA_ENV=development DOSSRA_DATA_DIR=/tmp/dossra DOSSRA_ADMIN_EMAIL=admin@example.ch DOSSRA_ADMIN_PASSWORD=change-me-now
uv run dossra bootstrap          # migrations, schedules, first admin, norm register
uv run dossra serve --port 8000  # API on :8000, docs at /api/docs
```

Try it with a local folder instead of a NAS:

```sh
echo "" | uv run dossra add-source Test --provider local.folder --settings '{"root_path": "/path/to/files"}' --groups projekte
uv run dossra seed ../demo-data/out/seed.json --source Test
```

Checks: `uv run ruff check src tests` and `uv run pytest`.

Web UI: `cd web && npm install && npm run dev` (http://localhost:5173, talks to the API on :8000). Build with
`npm run build` and set `DOSSRA_WEB_DIR=web/dist`. See [docs/web.md](docs/web.md).

## Settings

All settings are environment variables with the prefix `DOSSRA_` (see `backend/src/dossra/core/config.py`).
The important ones: `ENV` (`production` needs a licence key to index, `lab`, `development`; see
[docs/licensing.md](docs/licensing.md)), `DATABASE_URL`, `DATA_DIR` (index and secret key), `SECRET_KEY` (base64, 32 bytes; else a key
file is created in `DATA_DIR`), `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `OUTBOUND_ENABLED` (norm watch, address lookup),
`EMBEDDED_WORKERS`, `EMBEDDED_SCHEDULER`, `WEB_DIR`.

## Docs

- [docs/install.md](docs/install.md): install on a Synology NAS, update, back up, CI
- [docs/licensing.md](docs/licensing.md): licence keys: what they gate, states, issuing keys
- [docs/architecture.md](docs/architecture.md): how the parts fit, where code lives, rules that must hold
- [docs/migrations.md](docs/migrations.md): database migrations with Alembic: updates at an office, changing a table
- [docs/adding-a-connector.md](docs/adding-a-connector.md): write a new file source (Google Drive, SharePoint, ...)
- [docs/norms.md](docs/norms.md): the norm register and the SIA licence rule
- [docs/grundlagen.md](docs/grundlagen.md): the Grundlagen list (packs, full text vs register, "Zitiert in")
- [docs/extraction.md](docs/extraction.md): which file types are read, OCR, limits, error messages
- [docs/features.md](docs/features.md): System › Funktionen: content and area switches, presets by industry, setup step
- [docs/search.md](docs/search.md): the search language (German guide for the office) and how search works
- [docs/ai-answers.md](docs/ai-answers.md): AI answers in search: setup, what leaves the office, what the AI may read, checks
- [docs/web.md](docs/web.md): the web UI, its look and how to add a page
- [docs/saved-searches.md](docs/saved-searches.md): saved searches, their scopes and who may see or change them
- [docs/tags.md](docs/tags.md): nested tags on files, who may change them, the tag filter
- [docs/files.md](docs/files.md): the file details page, the in-app viewer and the Office preview
- [docs/project-types.md](docs/project-types.md): project types (Architektur, Tech, …) decide which module tabs a project shows
- [docs/grundstueck.md](docs/grundstueck.md): the Grundstück tab on projects, its free sources and their terms
- [docs/grundstuecke.md](docs/grundstuecke.md): parcel and building search, data sources and their terms, no owner data

## Licence

Copyright (c) 2026 BitsAndBricks. All rights reserved. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
