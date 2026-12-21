# Grundlagen

`/grundlagen` lists everything the office works to in one place: norms, laws, the office's own rules and contracts
(mock board "Idee 14: Grundlagen statt nur Normen"). It is built on the [norm register](norms.md): every row is a
`norm` entry with a **pack**. Editing an entry still happens on `/normen/:id`.

## Packs

| Key | Shown as | What goes in | Default for numbers like |
| --- | --- | --- | --- |
| `bau_ch` | Bau CH | SIA, VKF, cantonal building rules | everything not listed below |
| `recht_ch` | Recht CH | Swiss federal law (Fedlex) | `SR …` |
| `technik` | Technik | SN, EN, ISO, DIN | `SN …`, `EN …`, `ISO …`, `DIN …` |
| `eu_recht` | EU-Recht | EU regulations (EUR-Lex) | `EU …` |
| `eigene` | Eigene Vorgaben | the office's own rules (a file in the archive) | – |
| `vertraege` | Verträge und Fristen | contracts with a deadline (a file in the archive) | – |

An entry without a pack gets one from its number (`modules/grundlagen.py`, `default_pack`). Admins can change it in
the entry form, or with the `pack` column of a CSV import.

## Providers

Every entry carries its provider (`publisher`: SIA, VKF, SNV, ISO, Fedlex, EU, Büro, a canton) next to its number.
The list shows it under the number, the "Herausgeber" pill filters by it (the menu lists the providers in the chosen
pack with their counts), and "Gruppieren" puts the rows under provider or pack headings (`gruppe=herausgeber|paket`).

## Full text or register only

The "Text" column says whether Dossra can open the full text:

- **Volltext**: the entry has a link to a free public text (`full_text_url`, e.g. Fedlex, EUR-Lex, VKF) or points to
  a file in the office's archive (`file_path`, for own rules and contracts). A file opens only for people whose NAS
  groups allow it.
- **nur Register**: number, edition, status and the office's notes only.

Paid standards (numbers starting with SIA, SN, EN, ISO, DIN, VSS, or publisher SIA, SNV, ISO, DIN, CEN, VSS) are
**always register-only**. The API refuses a full-text link or file for them (422), a CSV import drops it, and the
list never shows one. Dossra never stores, quotes or links a copy of their text. The publisher's own viewer link
(`viewer_url`) is still fine.

## "Zitiert in"

How many files *you* can see mention the entry's number, as a phrase (`"SIA 265"`), from the search index. NAS
groups and member-only projects apply exactly as in the search, so the number never reveals hidden files. Counts
are cached for two minutes per set of groups. The side panel lists the first five files with the article, section
or page next to the hit (`Art. 19`, `Ziff. 3.1`, `S. 4`), linking to the file page with the number marked. Own rules
and contracts show "—": they are files themselves.

## Notes under the title

One line under the title, in the warning colour:

1. a contract deadline within 180 days ("Frist in 98 Tagen, Erinnerung am 27.02."), else
2. the newest open alert linked to the entry (watched page changed, edition replaced, deadline reached). Project
   alerts only show for projects you can see.

The daily job `grundlagen.check_deadlines` (5:35 Swiss time, System › Aufgaben) raises one alert per entry 30 days
before its `deadline`.

## API

| Route | What |
| --- | --- |
| `GET /api/grundlagen?paket=&status=&herausgeber=&zitiert=ja\|nein&q=` | Rows, plus counts per pack and per provider under the same filters. Without `status`, older editions that have a newer one are left out. |
| `GET /api/grundlagen/{id}` | Side panel: source, editions, notes, alerts, citing files, whether a watch exists. |

Writing goes through `/api/norms` (fields `pack`, `full_text_url`, `file_path`, `deadline`) and `/api/watches`
("Änderungen verfolgen" adds a watch on the full-text or viewer link; admins only).

## Code

- `backend/src/dossra/modules/grundlagen.py`: packs, paid rule, citation counts, notes, deadline job.
- `backend/src/dossra/api/grundlagen.py`: the two routes.
- `web/src/pages/norms/GrundlagenPage.tsx` and `grundlagen.css`: the page.
- Tests: `backend/tests/test_grundlagen.py` (no database), `backend/tests/test_grundlagen_api.py` (Postgres),
  `web/src/pages/norms/norms.test.tsx`.

## Not built yet

The mock's other two cards are design notes, not features: the name for the area (we use "Grundlagen", the
recommendation) and switching packs on and off under System › Funktionen (board "Idee 12").
