# System › Funktionen and presets

Mock boards "Idee 12" (Funktionen und Inhalte ein- und ausschalten) and "Idee 19" (Vorlagen nach Branche).

## What it does

| Part | Where | Effect |
|---|---|---|
| **Inhalte** (content) | System › Funktionen | What the indexer reads: text in documents, OCR, photo metadata, video metadata, plans and 3D (IFC, DXF), music and audiobooks. Off = found by name and folder only. |
| **Bereiche** (areas) | System › Funktionen | What the office sees: Projekte, Normen und Gesetze, Fragen, Doppelte Dateien, Notizen, Neu in meinen Projekten. Off = gone from the rail, the search filters and (norms) the search results. **The data stays**; switching on again brings it back. |
| **Vorlage** (preset) | Setup step `/einrichtung`, System › Funktionen | Sets all switches at once and renames labels, e.g. Projekte -> Mandanten (Treuhand), Liegenschaften (Immobilien), Aufträge (Handwerk). Changing a switch by hand makes it "Eigene" and keeps the labels. |

Presets: Architekturbüro (default), Ingenieurbüro, IT und Technik, Treuhand und Verwaltung, Immobilien, Handwerk und
Holzbau, Privat / Heim-NAS, Nur Dateisuche, Eigene.

Fragen (KI) is built, see [ai-answers.md](ai-answers.md). Notizen and the "Neu" feed are not built yet; their switches are stored and marked "später" so the pages can
ask for them when they arrive.

## Rules

- **Content change = re-read.** Switching content on or off marks the matching files as pending and queues
  `index.process_pending` (see [jobs.md](jobs.md)). Switching off asks first in the UI, because the text leaves the
  index. Switching OCR re-reads PDFs and images.
- **Areas only hide.** Nothing is deleted. Pages of an area that is off show "ausgeschaltet" instead of a 404.
- **Setup once.** Until an admin picks a preset, admins are sent to `/einrichtung` (members never are). "Später" keeps
  Architekturbüro. Existing installs see it once after the update; picking Architekturbüro changes nothing.
- Module packages and licence gating are separate (ADR-0001, issue #104). Presets only switch what the base app has.

## Code

| What | File |
|---|---|
| Switches, presets, re-read, `reads()` for the indexer | `backend/src/dossra/modules/features.py` |
| Storage: table `app_setting`, key `features` (JSON) | `core/models.py`, migration `0004_app_setting.py` |
| API: `GET/PUT /api/admin/features` (admins); `/api/auth/me` returns `features` | `api/features.py`, `api/auth.py` |
| Indexer gate | `modules/indexing.py` (`_process_one`) |
| Norms hidden from search when the area is off | `api/search.py` |
| German texts, presets' titles and chips, `useFeatures()` | `web/src/features.ts` |
| Page and setup step | `web/src/pages/admin/FeaturesPage.tsx`, `web/src/pages/setup/SetupPage.tsx` |
| Rail and names | `web/src/shell/nav.tsx` (`area` on a section, `sectionsFor()`) |

## Adding a switch or a preset

1. Switch: add the key to `CONTENT` or `AREAS` in `modules/features.py` and a value in every preset in `PRESETS`.
   Content switches also need their file endings in `CONTENT_EXT`.
2. Add the German label and help line to `CONTENT_TEXT` or `areaText()` in `web/src/features.ts`, and the key to the
   `ContentKey`/`AreaKey` type.
3. Area: give the rail section `area: '<key>'` in `web/src/shell/nav.tsx`, and wrap its route with `area()` in
   `App.tsx`.
4. Preset: add it to `PRESETS` (backend) and `PRESET_TEXT` (web).
5. Tests: `backend/tests/test_features.py`, `web/src/features.test.tsx`.
