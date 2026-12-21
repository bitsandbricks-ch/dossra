# Project types

Board "Idee 22: Projekttyp bestimmt Module und Reiter" (Mike approved 2026-12-21, issue #145). Related:
[ADR-0001](adr/0001-modules-as-signed-packages-gated-by-licence.md) (modules and licence), [projects.md](projects.md),
[grundstueck.md](grundstueck.md), [features.md](features.md).

Every project has a **type**. Projekte itself stays in Dossra Basis; the type only decides which module parts the
project shows, for example the Grundstück tab.

| Type | Module | Parts (tabs) |
|---|---|---|
| `allgemein` | Basis, always there | Übersicht |
| `architektur` | Architektur | Übersicht, Grundstück |
| `ingenieur` | Ingenieur | Übersicht, Grundstück |
| `immobilien` | Immobilien | Übersicht, Grundstück |
| `tech` | Tech | Übersicht |
| `treuhand` | Treuhand | Übersicht |
| `privat` | Privat | Übersicht |

Planned parts (Grundlagen per project, Verträge for Tech, Liegenschaft for Immobilien) are not built yet.

## Rules

- **Picking:** the project form offers only types whose module is active, in trial or in grace, plus Allgemein. With
  only one such type the picker is hidden. A new project starts with the type of the office's preset
  (Architekturbüro -> `architektur`, IT und Technik -> `tech`, others without a module -> `allgemein`).
- **Ended module:** its projects keep their type and tabs, **read-only**. Stored Grundstück data stays readable; new
  fetches and new ÖREB PDFs answer 402. New projects can't pick the type (402).
- **Changing the type** only hides tabs. Nothing is deleted; switching back shows the data again.
- **Grundstück** belongs to types with the `grundstueck` part: only they show the tab and the address, Gemeinde and
  E-GRID fields, run `site.fetch`, and are found by the search fields `zone:`, `es:`, `egrid:`, `parzelle:`,
  `baugrundklasse:`.
- **Upgrade:** migration 0008 gives every existing project the type of the saved preset (none saved: `architektur`),
  so the pilot office sees no change. `dossra seed` does the same unless seed.json names a `type`.

## Code

| What | File |
|---|---|
| Types, parts, licence checks | `backend/src/dossra/modules/project_types.py` |
| Column `project.type` | `core/models.py`, migration `0008_project_type.py` |
| `GET /api/projects/types`, `type` on create/patch, `typ=` filter, `type_info` on the detail | `api/projects.py` |
| Grundstück gate (tab 404, fetch skip, 402 for ended modules, search fields) | `api/site.py`, `modules/site.py` |
| Picker, tabs, list filter, read-only note | `web/src/pages/projects/` (`ProjectFormPage`, `ProjectTabs`, `ProjectListPage`, `ProjectDetailPage`, `GrundstueckPage`) |
| Tests | `backend/tests/test_project_types.py`, `test_site_api.py`, `web/src/pages/projects/*.test.tsx` |

## Adding a type or a part

1. Type: add a `ProjectType` to `TYPES` in `modules/project_types.py` (module id from `core/module_registry.py`), add
   its id to `ProjectTypeId` in `web/src/pages/projects/api.ts`, and map a preset to it in `PRESET_TYPE` if one fits.
2. Part: add its key to `PARTS`, list it on the types that use it, add it to `ProjectPart` in `api.ts`, show the tab
   in `ProjectTabs.tsx`, and check `project_types.has_part` / `part_writable` in its API and jobs.
3. Tests in `test_project_types.py` and `projects.test.tsx`.
