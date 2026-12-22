# System pages (/admin)

The System section is for admins only. `App.tsx` shows it to admins, and every `/api/admin/*` call checks again
(403 for everyone else). The code lives in `web/src/pages/admin/`; the API is `backend/src/dossra/api/admin.py` (jobs: `api/admin_jobs.py`).

| Page | Path | What it does |
|---|---|---|
| Übersicht | `/admin` | "Was liegt auf meinem NAS?": size, files, share indexed, growth, space by type, formats, data per year, facts, biggest folders and files as a tree; "Index neu aufbauen" at the bottom. Details: [overview.md](overview.md) |
| Datenquellen | `/admin/quellen` | One row per source: address, files, last read, state in plain German; ⋯ menu with Duplizieren, Jetzt lesen, Verbindung testen, Pausieren, Entfernen |
| Quelle hinzufügen | `/admin/quellen/neu` | Pick a connector, fill in its form, "Verbindung testen", save |
| Quelle | `/admin/quellen/:id` | Sections Verbindung, Lesen, Wer sieht was (folder rules), Öffnen auf dem Mac, a save bar; state, last runs and actions on the right |
| Funktionen › Daten aus Bund und Kantonen | `/admin/funktionen/daten` | Public data modules (Schweiz, Kanton Schwyz): switch modules and parts on and off, see each source's access terms and last query. Details: [data-modules.md](data-modules.md) |
| Ausschlüsse | `/admin/ausschluesse` | Rules that keep files out of search: a folder, a name pattern, file types or one file, always or only for some search words. Only hide, never widen rights. Details: [search.md](search.md#ausschlüsse-dateien-von-der-suche-ausnehmen) |
| Doppelte Dateien | `/admin/doppelte` | Files with identical content (SHA-256): original, copies, space taken twice; filters, list for Excel. Never deletes. Details: [duplicates.md](duplicates.md) |
| Personen und Rechte | `/admin/personen` | People, role (Admin / Mitglied), NAS groups, password, active |
| Aufgaben | `/admin/aufgaben` | Jobs now (live), history and schedules (weekdays + time, Swiss time); side panel with steps and log, and a full page per job (`/admin/aufgaben/<id>`); start a task. Details: [jobs.md](jobs.md) |
| Module und Lizenz | `/admin/lizenz` | Dossra Basis and the six modules with their state and add-ons (board "Idee 20"); licence key: state, licensee, dates, limits; paste a new key. Without a valid key indexing pauses; an ended module stays readable ([licensing.md](licensing.md)) |

## Adding a source on the fly

Nothing is mounted into the container and no path is added to it. A source is a row in the `source` table: the
connector id, its settings (server, share, folder, account …) and its secrets. The admin adds it in the browser:

1. Pick a connector (from `GET /api/admin/providers`).
2. The form is built from the connector's pydantic `Settings` model (`settings_schema`) and its `secrets` list.
   For connectors with `server` and `share` fields, "Adresse einfügen" takes an address copied from Finder
   (`smb://dossra@nas.buero.local/Projekte/2024`) or Windows (`\\nas\Projekte\2024`) and fills server, share,
   subfolder, account and the "open in Finder" address.
3. "Verbindung testen" calls `POST /api/admin/sources/check` with the unsaved form, so a wrong server or password
   shows up before saving.
4. Save. Passwords are sealed with AES-256-GCM (`core/crypto.py`, key from `DOSSRA_SECRET_KEY` or the key file in
   the data volume) and never sent back to the browser: the API only says whether one is stored. Leaving a password
   field empty when editing keeps the stored one.

A new connector (WebDAV, OneDrive, Google Drive …) needs no change to these pages: register the provider (see
`docs/adding-a-connector.md`) and its settings and secrets appear in the form. German labels for common setting
names (`server`, `share`, `username`, `url` …) are in `web/src/pages/admin/settingsForm.ts` (`LABELS`); other
fields use the pydantic `title` and `description`, so write those in German. Supported field types: text, number,
yes/no, list of texts, optional text.

## Folder rules

Rules mirror the NAS groups: a folder path in the source and the groups that may see it. The most specific rule wins;
no groups means nobody, `*` means every signed-in person. Admins do not bypass rules. The folder field suggests
subfolders from `GET /api/admin/sources/{id}/folders?parent=…`, which reads the paths Dossra has listed (so it is
empty before the first sync). Saving or deleting a rule queues a background job that updates the rights in the index.

## API added for these pages

- `GET /api/admin/exclusions`: `{rules: [{id, kind, pattern, source, words, enabled, files, examples}]}`;
  `POST /api/admin/exclusions/preview` (count and examples for an unsaved rule), `POST`, `PATCH /{id}`, `DELETE /{id}`.

- `POST /api/admin/sources/check`: body `{provider_id, settings, secrets, source_id?}`, answer `{ok, detail}`.
  With `source_id`, empty secrets use the stored ones (edit form).
- `GET /api/admin/sources/{id}/folders?parent=Projekte`: `[{path, name, files}]`, direct subfolders only.

## Tests

- Backend: `backend/tests/test_admin_api.py` needs Postgres. Set
  `DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost:5432/dossra_test` (the tables in that
  database are dropped and created again); without it the tests are skipped.
- Web: `cd web && npm test` (`settingsForm.test.ts`, `AdminPages.test.tsx` with a fake server).

## Datenquellen (boards "Idee 24" and "Idee 24b")

- **State in plain German.** `backend/src/dossra/modules/source_status.py` turns `Source.last_status` (what the last
  sync or test wrote, often a connector's raw error) into `state_state` (ok, error, paused, never), `state_text`
  ("Passwort fehlt", "Anmeldung abgelehnt", "Freigabe nicht gefunden", "NAS nicht erreichbar", …) and
  `state_hint` (what to do). A new connector error that people see often: add a line to `KNOWN` there.
- **Duplizieren.** `POST /api/admin/sources/{id}/duplicate` with `name`, the settings that differ (e.g.
  `{"share": "Administration"}`) and `copy_rules`. The server copies the other settings, the sealed secrets (sealed
  again for the new id, never sent to the browser), default groups and OCR, then starts a first read. Folder rules
  only with `copy_rules`, because another share rarely has the same folders. The open address for the Mac is cleared:
  it belonged to the old share.
- **The form** (`SourceForm.tsx`) still comes from the connector's settings schema. `exclude` goes to Lesen,
  `open_url` to Öffnen auf dem Mac, `username` next to the password, the rest to Verbindung. A share connector gets
  one address field; its parts open with "Einzeln bearbeiten". The save bar lists what differs from the stored source.
  Folder rules apply at once, apart from the save bar.
- `GET /api/admin/sources/{id}` adds the last five `sources.sync` runs and the next automatic read.

## Inhalt of a source (board "Idee 5")

`/admin/quellen/<id>` opens the tab **Inhalt**: what Dossra holds of this source, folder by folder. The settings moved
to the tab **Einstellungen** (`/admin/quellen/<id>/einstellungen`); the list's "Bearbeiten" goes there.

- Counts on top: files, in the index, waiting, only name and data, problems, folders.
- Chips `Alle / Probleme / Wartet / Nur Name`, plus Dateityp, Geändert and a name filter. Without a filter the list
  shows the open folder's subfolders and files. With a filter it shows matching files in the folder **and below**,
  each with its subfolder, so "Probleme" lists every problem at once.
- The folder tree (same look as the folder browser) shows a red count of problem files per folder.
- Each file's state is said in plain German: `Im Index` (with page count, `· OCR` when the text came from OCR),
  `Nur Name und Daten` / `Kein Text gefunden`, `Wartet`, or a problem (`Passwortgeschützt`, `Datei beschädigt`,
  `Zu gross`, `Zeitüberschreitung`, `NAS-Fehler beim Lesen`, else `Nicht lesbar`). The raw error stays in the second
  line. The mapping is `state_of()` in `backend/src/dossra/api/admin_content.py`; add a pattern to `PROBLEMS` when a
  new error text shows up.
- **NAS groups still apply.** The page uses the admin's own groups like the folder browser. Files in folders the
  admin can't see are only counted ("N Dateien liegen in Ordnern, die du auf dem NAS nicht siehst"), never named.
- Files that an exclusion rule hides are not in the index at all, so they are not listed here.

API: `GET /api/admin/sources/{id}/content?pfad=&zustand=alle|probleme|wartet|nurname&typ=pdf&geaendert=30&name=&offset=`
returns `totals`, `types`, `levels` (the tree from the top down to `pfad`), `files` (50 per page, `more` for the next
page). Tests: `backend/tests/test_admin_content.py`, web in `AdminPages.test.tsx`.
