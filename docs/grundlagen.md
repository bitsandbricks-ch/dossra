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

## Änderungen automatisch verfolgen

Dossra notices when a law or free rule in the register changes and raises an alert ("Neue Fassung: SR 700
Raumplanungsgesetz (RPG) (Fassung gültig ab 01.01.2027)"), linked to the entry. It is the weekly job
`norms.check_watches` (Monday 6:00 Swiss time, System › Aufgaben; "Jetzt prüfen" on `/meldungen/seiten`).

- Every entry with a free full-text link to **Fedlex** or **EUR-Lex** gets its own watch, marked "automatisch".
- When the register has a **VKF** entry, the VKF news feed is watched once (not one watch per VKF entry).
- **Paid standards** (SIA, SN, EN, ISO, DIN, VSS) are never checked: they stay register-only. Their new editions
  come in as before, by an admin registering the new edition (`norms.check_replacements`).
- Automatic watches show on `/meldungen/seiten` with their source and current version. To stop one, pause it: a
  deleted automatic watch comes back on the next run, a paused one stays off.
- The first check of a watch only records the current version. Only a later, newer version raises an alert, and
  the same version never alerts twice.
- Dossra reads dates, version numbers, feed titles and links only, never the text of a law or rule.
- Off when `DOSSRA_OUTBOUND_ENABLED=false`.

### Sources and their terms (checked 21.12.2026)

| Source | How Dossra asks | Why this is allowed | Load |
| --- | --- | --- | --- |
| Fedlex (Bundesrecht, `SR …`) | SPARQL at `fedlex.data.admin.ch/sparqlendpoint`: newest consolidation date (`jolux:dateApplicability`) of each act, by its ELI (`cc/1979/1573_1573_1573`). Dates in the future are announced versions, and count too. | The Federal Chancellery publishes the endpoint for programmatic use (Linked Data). Federal acts are not protected by copyright (URG Art. 5). Only dates are read. | 1 query a week for all acts (50 per query). |
| EUR-Lex (`EU …`) | SPARQL at the EU Publications Office (Cellar, `publications.europa.eu/webapi/rdf/sparql`): newest consolidated version (`02011R0305-20260529`) of each act, by its CELEX number. | EUR-Lex names Cellar (SPARQL and REST) as the channel for automated access; reuse is free with the source named (Commission Decision 2011/833/EU). | 1 query a week for all acts. |
| VKF Brandschutzvorschriften | The official RSS feed `www.bsvonline.ch/rss/de.xml` ("Aktuell"). A new item raises an alert with its title and link. | VKF offers the feed for subscribing. No `robots.txt` rules. Only titles and links are kept; VKF text stays link-only until VKF agrees in writing. | 1 request a week. |
| Other public pages (cantonal law, SIA news, …) | Added by hand on `/meldungen/seiten`. The page text is fingerprinted; a different fingerprint is a change. A feed address (`…/rss`, `.xml`) is read as a feed instead. | Ordinary page reading, once a week, 3 seconds between requests. | 1 request per page a week. |
| Cantonal law collections (LexFind) | **Not automated.** | LexFind publishes no API or terms of use (only its own website uses `/api/fe/`). Ask LexFind before automating it. Until then, add the canton's own law page as a watch by hand. | – |

How a source is chosen: from the link (`modules/watch_sources.py`, `detect_source`). Fedlex links
(`fedlex.admin.ch/eli/cc/…`) and EUR-Lex links (`/eli/reg|dir|dec/…` or `CELEX:…`) use their law source, feed
addresses the feed, everything else the page text. Changing a watch's address picks the source again.

The bundled register's Fedlex links (SR 220, 235.1, 700, 151.3) were checked against the Fedlex endpoint on
21.12.2026.

## API

| Route | What |
| --- | --- |
| `GET /api/grundlagen?paket=&status=&herausgeber=&zitiert=ja\|nein&q=` | Rows, plus counts per pack and per provider under the same filters. Without `status`, older editions that have a newer one are left out. |
| `GET /api/grundlagen/{id}` | Side panel: source, editions, notes, alerts, citing files, whether a watch exists. |

Writing goes through `/api/norms` (fields `pack`, `full_text_url`, `file_path`, `deadline`) and `/api/watches`
("Änderungen verfolgen" adds a watch on the full-text or viewer link; admins only).

## Code

- `backend/src/dossra/modules/grundlagen.py`: packs, paid rule, citation counts, notes, deadline job.
- `backend/src/dossra/modules/watch_sources.py`: automatic watches, Fedlex and EUR-Lex queries, feeds. The job itself
  is `check_watches` in `modules/norms.py`.
- `backend/src/dossra/api/grundlagen.py`: the two routes.
- `web/src/pages/norms/GrundlagenPage.tsx` and `grundlagen.css`: the page.
- Tests: `backend/tests/test_grundlagen.py` and `test_watch_sources.py` (no database),
  `backend/tests/test_grundlagen_api.py` and `test_watch_check.py` (Postgres, sources faked),
  `web/src/pages/norms/norms.test.tsx`.

## Not built yet

The mock's other two cards are design notes, not features: the name for the area (we use "Grundlagen", the
recommendation) and switching packs on and off under System › Funktionen (board "Idee 12").
