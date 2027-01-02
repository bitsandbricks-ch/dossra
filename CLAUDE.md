# Dossra: notes for Claude

File and norm search for Swiss architecture offices, self-hosted. Start with [README.md](README.md) (run, settings, list
of docs) and [docs/architecture.md](docs/architecture.md) (parts and the rules that must hold).
The status of the work is in the GitHub issues and pull requests.

## Rules

- Keep it simple and conventional. Mike maintains this code himself: no clever abstractions, reuse what is there.
- A person only ever sees files their NAS groups allow, in lists and in counts too. Hidden means 404, never 403.
- The NAS is read-only for Dossra. Client files and the index stay in the office.
- SIA and other paid norms are register entries only. Never quote or reconstruct their text.
- Every answer names document, page and edition, or says "nicht gefunden". A research aid, not a compliance check.
- UI text and the office guide are German (Swiss spelling, du-form); code, comments and docs for Mike are English.
- Look and wording: [docs/web.md](docs/web.md). Demo data uses invented offices and projects only.

## Work

- One issue per branch and PR. The PR closes its issue and updates the docs it touches.
- Changed a table: add an Alembic migration ([docs/migrations.md](docs/migrations.md)).
- Changed index fields or analyzers: raise `SCHEMA_VERSION` in `backend/src/dossra/search/index.py`.

## Checks (the same as CI)

```sh
cd backend && uv run ruff check src tests && uv run pytest
cd web && npm run build && npm test
```

Database tests are skipped without `DOSSRA_TEST_DATABASE_URL`. Point it at a database just for tests: they empty it.
The SMB tests also need Samba and root ([docs/testing-smb.md](docs/testing-smb.md)).
