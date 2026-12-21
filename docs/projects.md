# Projects

A project groups what belongs to one job: its NAS folders, the people working on it, the norm editions it is built
to, and alerts when one of those editions is replaced. Linking folders is optional; a project without folders still
holds members and norms.

Every project has a type that decides its module tabs (Grundstück and later others): see [project-types.md](project-types.md).

## Who may do what

| Role                          | See the project | Search in it | Change it, link folders, members, norms | Create, delete, change visibility |
| ----------------------------- | --------------- | ------------ | ---------------------------------------- | --------------------------------- |
| Admin                         | yes             | yes          | yes                                      | yes                               |
| Projektleitung (`leitung`)    | yes             | yes          | yes                                      | no                                |
| Mitarbeit (`mitarbeit`)       | yes             | yes          | no                                       | no                                |
| Nur lesen (`lesen`)           | yes             | yes          | no                                       | no                                |
| Not a member                  | only if visibility is `buero` | yes, same rule | no                              | no                                |

A project with visibility `mitglieder` is a 404 for everyone outside it, and its files are left out of their searches.

## The NAS always wins

A project only narrows a search and adds context. It never shows more than the NAS allows, for admins too:

- The project page lists a linked folder only if the person can see at least one file in it. Other linked folders
  appear only as a count ("1 weiterer Ordner ist … gesperrt"), with no name or path.
- File counts per folder count only the files the person may see.
- The folder picker (`GET /api/projects/{id}/folder-options`) is built from the index, filtered by the person's NAS
  groups, so a folder with no visible files never shows up.
- Linking a folder the person cannot see answers 404, the same as a folder that does not exist.
- Folder paths are matched as whole folder names, and `_` and `%` in names are taken literally.

## API

| Call                                              | Who            | What                                                    |
| ------------------------------------------------- | -------------- | ------------------------------------------------------- |
| `GET /api/projects?q=&status=`                    | everyone       | projects the person may see                             |
| `POST /api/projects`                              | admin          | create                                                  |
| `GET /api/projects/{id}`                          | may see        | detail: folders, hidden_folders, members, norms, alerts |
| `PATCH /api/projects/{id}`                        | lead, admin    | change (visibility: admin only)                         |
| `DELETE /api/projects/{id}`                       | admin          | delete                                                  |
| `GET /api/projects/{id}/folder-options?source_id=&path=` | lead, admin | folder picker                                    |
| `POST /api/projects/{id}/folders`, `DELETE …/folders/{fid}` | lead, admin | link and unlink a folder                       |
| `GET /api/projects/{id}/people`                   | lead, admin    | people who can be added as members                      |
| `PUT /api/projects/{id}/members`, `DELETE …/members/{uid}` | lead, admin | add, change role, remove                        |
| `PUT /api/projects/{id}/norms`, `DELETE …/norms/{nid}` | lead, admin  | link a norm edition (with an office note), unlink       |
| `GET /api/search?projekt={id}&q=`                 | may see        | search inside the project                               |
| `GET /api/projects/{id}/grundstueck`, `POST …/aktualisieren`, `GET …/karte/{name}`, `POST`/`GET …/oereb-pdf` | may see | Grundstück tab, see [grundstueck.md](grundstueck.md) |

## Web pages

`web/src/pages/projects/`: `routes.tsx` (`/projekte`, `/projekte/neu`, `/projekte/:id`, `/projekte/:id/grundstueck`, `/projekte/:id/bearbeiten`),
`api.ts` (the calls above), `ProjectListPage`, `ProjectDetailPage` (search, folders, members, norms, alerts),
`ProjectFormPage`, `FolderPicker`, `ProjectSearch`, `ProjectTabs`, `GrundstueckPage` ([grundstueck.md](grundstueck.md)). Tests: `projects.test.tsx` (fake server, no network).

## Tests

- Web: `cd web && npm test`.
- API against Postgres: `backend/tests/test_projects_api.py`. It needs a throwaway database (all tables in it are
  dropped) and is skipped without one:

  ```sh
  createdb dossra_test
  DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost/dossra_test uv run pytest tests/test_projects_api.py
  ```
