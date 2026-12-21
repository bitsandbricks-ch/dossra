# Database migrations

The database schema is managed with [Alembic](https://alembic.sqlalchemy.org/). The tables are defined in
`backend/src/dossra/core/models.py`; every change to them ships as a migration script in
`backend/src/dossra/migrations/versions/`.

## At an office: nothing to do

`dossra bootstrap` runs on every container start and calls `dossra migrate`, which applies all migrations that
the database does not have yet. So an update is just pulling the new image and starting it (see
[install.md](install.md#update)). A failed migration rolls back completely (Postgres runs it in one transaction)
and the server does not start; the old image still works with the old database.

Back up the database before every update ([install.md](install.md), section Backup).

Installs from before Alembic (tables made by the old `create_all`, no `alembic_version` table) are recognised on
the first `dossra migrate`: they are marked as being at the baseline (`0001`) and then upgraded like every other
install. Their data stays.

Commands, run inside the container (`sudo docker compose exec dossra ...`) or in `backend/` with `uv run`:

```sh
dossra migrate                 # apply all missing migrations (bootstrap does this too)
uv run alembic current         # which revision the database is at (dev only, needs DOSSRA_DATABASE_URL)
uv run alembic history         # all migrations
```

## Changing a table (developers)

1. Change the model in `core/models.py`.
2. Generate a migration against a database that is at the latest revision:

   ```sh
   cd backend
   export DOSSRA_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost:5432/dossra
   uv run dossra migrate                                   # bring the dev database up to date first
   uv run alembic revision --autogenerate -m "add norm comment"
   ```

   This writes `src/dossra/migrations/versions/<id>_add_norm_comment.py`.
3. Read the script. Autogenerate does not notice renamed columns or tables (it drops and adds them, losing the
   data), and cannot fill a new `NOT NULL` column in existing rows. Fix those by hand: `op.alter_column(...,
   new_column_name=...)`, or add the column nullable, fill it with `op.execute("UPDATE ...")`, then make it
   `NOT NULL`.
4. Apply it: `uv run dossra migrate`.
5. Run the tests. `tests/test_migrations.py` checks a fresh install, an upgrade from a pre-Alembic install, an
   upgrade from the baseline through every migration, and that the models match the migrations. If you change a
   model and forget the migration, `test_models_match_migrations` fails and lists the difference.

Rules:

- Never edit a migration that is on `main`: offices may already have run it. Write a new one.
- One migration per change, with a short name that says what it does.
- Data changes (filling or converting rows) go in the same migration as the schema change they belong to.
- `downgrade()` is generated too, but Dossra does not roll back in production: restore the backup instead.

The job claim function (`dossra_claim_jobs` in `core/jobs.py`) and the system schedules are not migrations: `dossra
migrate` recreates them on every run, so changing them needs no migration.
