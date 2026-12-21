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
| `eu_recht` | Recht EU | EU regulations (EUR-Lex) | `EU …` |
| `audit` | Audit und Managementsysteme | ISO management-system and audit standards (9001, 14001, 45001, 19011 …) | – |
| `it` | IT und Informationssicherheit | ISO/IEC 27000 family, 22301, 20000-1, 42001 | – |
| `eigene` | Eigene Vorgaben | the office's own rules (a file in the archive) | – |
| `vertraege` | Verträge und Fristen | contracts with a deadline (a file in the archive) | – |

An entry without a pack gets one from its number (`modules/grundlagen.py`, `default_pack`). Admins can change it in
the entry form, or with the `pack` column of a CSV import.

## Providers

Every entry carries its provider (`publisher`: SIA, VKF, SNV, ISO, Fedlex, EU, Büro, a canton) next to its number.
The list shows it under the number, the "Herausgeber" pill filters by it (the menu lists the providers in the chosen
pack with their counts), and "Gruppieren" puts the rows under provider or pack headings (`gruppe=herausgeber|paket`).

## Full text or register only

The "Text" column says what Dossra has of the entry's text:

- **Volltext im Index**: the text is in Dossra's own index, page by page. A search finds the entry by any word of
  it, and the hit names code, edition and page ("VKF-BSR 16-15:2015, S. 7").
- **Volltext-Link**: the entry has a link to a free public text (`full_text_url`, e.g. Fedlex, EUR-Lex, VKF) or
  points to a file in the office's archive (`file_path`, for own rules, contracts and own copies of paid
  standards). A file opens only for people whose NAS groups allow it.
- **nur Register**: number, edition, status and the office's notes only.

## Full text in the index

Admins switch **Volltext im Index** on per entry (form field, or "Volltext indexieren" in the side panel; CSV and
`norm_register.json` column `text_indexed`). Then the job `grundlagen.load_text` reads the text:

1. from the office's own file (`file_path`), copied from the file's already extracted pages, else
2. from the public link (`full_text_url`): PDF or HTML is downloaded by the server and read like a file.

The text is stored in the table `norm_page` and indexed as one entry per page (kind `norm`). Text from an office
file carries that file's NAS groups, so people who can't see the file don't find the text either; the register entry
stays visible. When the file changes on the NAS, the text is read again ten minutes later; new NAS groups or a
deleted file reach the index at the next sync.

**Lizenz und Quelle** (`licence_note`) records where the text comes from and on what terms. If it is left empty,
Dossra writes one, e.g. for VKF: "© VKF. Frei lesbar auf bsvonline.ch ... bei Einwand der VKF auf «nur Link»
zurückstellen."

**Back to link-only** ("Nur Link (Text entfernen)", or `text_indexed: false`): the stored text and its index entries
are deleted; the link, the file path and the licence note stay, so the entry can be switched on again later.

The bundled register (`backend/src/dossra/data/norm_register.json`) has the four VKF rules on with links to their PDFs
on `services2.vkf.ch` (checked 2026-12-21). VKF publishes them free to read but grants no reuse licence (checked
bsvonline.ch Impressum and vkg.ch/de/rechtliches, 2026-12-21); Mike decided to index them and switch back if VKF
objects. The server needs outbound HTTPS to that host to load them.

### Own copy: upload or NAS link

Admins give an entry the office's own copy in the side panel under **Eigene Kopie**:

- **PDF hochladen**: the PDF is kept in Dossra's data folder (`DATA_DIR/grundlagen/<id>.pdf`), never sent
  anywhere, and "Volltext im Index" goes on. Everyone signed in can open it ("Volltext öffnen"), and its text is
  searchable for the whole office. "Entfernen" deletes the file. API: `POST/GET/DELETE /api/norms/{id}/datei`
  (PDF only, at most 150 MB).
- **Mit NAS verknüpfen**: pick a file or a folder from the index (`GET /api/grundlagen-pfade?q=`, only what you may
  see). A folder brings the text of every file in it (at most 200), each page labelled with its file
  ("SIA 265.pdf, S. 4"). Every page keeps its own file's NAS groups, so people find only text from files the NAS
  lets them open. New or changed files in the folder are read again after the next sync. "Lösen" removes the link.

Order when more than one is set: uploaded PDF, then NAS file or folder, then public link. "Nur Link" works the same
for all three: the text leaves the index, the file and link stay.

### Reading the full text inline

The details page (`/normen/:id`) has a **Volltext** card with two views:

- **Dokument**: the PDF in the file page's pdf.js viewer. Dossra shows the uploaded copy first, then the copy of the
  public link (VKF) that the loader keeps in `DATA_DIR/grundlagen/<id>-quelle.pdf` while the text is indexed, then a
  linked NAS file through the file preview (NAS permissions apply). "Nur Link" deletes the kept copy.
- **Text**: the text in the index, page by page (20 at a time) with the page label to cite. Pages read from a NAS file
  you may not open are left out and counted.

Paid standards never get a downloaded copy: only the office's own upload or NAS file is shown.

### Paid standards

Paid standards (numbers starting with SIA, SN, EN, ISO, DIN, VSS, or publisher SIA, SNV, ISO, DIN, CEN, VSS) get
their full text **only from the office's own copy** (`file_path`), never downloaded. The text stays in the office.

The office setting **Bezahlte Normen** (admins, button in the Grundlagen header; `GET/PUT
/api/grundlagen-einstellungen`, key `grundlagen` in `app_setting`) decides whether this is allowed. Default:
allowed (Mike, 2026-12-21). Switched to "nur Register", every paid standard's text leaves the index, links stay,
and the API refuses a link, file or full text for them again (422); a CSV import drops them.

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
| `GET /api/grundlagen/{id}/dokument` | The PDF to show inline (upload, else the kept copy of the public link); 404 if none. |
| `GET /api/grundlagen/{id}/seiten?von=&anzahl=` | The indexed text page by page; pages from NAS files you may not see are left out (`hidden`). |
| `GET /api/grundlagen/{id}` | Side panel: source, editions, notes, alerts, citing files, whether a watch exists, full-text state and licence note. |
| `GET/PUT /api/grundlagen-einstellungen` | `{paid_full_text}`: may paid standards be indexed from own copies (PUT: admins). |

Writing goes through `/api/norms` (fields `pack`, `full_text_url`, `file_path`, `deadline`, `text_indexed`,
`licence_note`) and `/api/watches`
("Änderungen verfolgen" adds a watch on the full-text or viewer link; admins only).

## Code

- `backend/src/dossra/modules/grundlagen.py`: packs, paid rule and setting, full-text loader job, citation counts,
  notes, deadline job.
- `backend/src/dossra/modules/indexing.py`: `norm_text_docs` (one index entry per page) and `_refresh_norm_texts`
  (follows the office file after a sync).
- `backend/src/dossra/modules/watch_sources.py`: automatic watches, Fedlex and EUR-Lex queries, feeds. The job itself
  is `check_watches` in `modules/norms.py`.
- `backend/src/dossra/api/grundlagen.py`: list, side panel and the paid-standard setting.
- `web/src/pages/norms/GrundlagenPage.tsx` and `grundlagen.css`: the page.
- Tests: `backend/tests/test_grundlagen.py` and `test_watch_sources.py` (no database),
  `backend/tests/test_grundlagen_api.py` and `test_watch_check.py` (Postgres, sources faked),
  `web/src/pages/norms/norms.test.tsx`.

## Not built yet

The mock's other two cards are design notes, not features: the name for the area (we use "Grundlagen", the
recommendation) and switching packs on and off under System › Funktionen (board "Idee 12").

## Request to SIA (draft, for Mike to send)

Dossra does not use norm text in AI answers yet. Before it does, SIA has to agree in writing. Draft (German), to
send to SIA (Normen und Rechtsfragen, e.g. via the contact form on sia.ch or the address on the latest licence
terms):

> **Betreff: Anfrage zur Nutzung von SIA-Normtexten in einer büro-internen Suche mit KI-Antworten**
>
> Sehr geehrte Damen und Herren
>
> Wir entwickeln Dossra, eine Such-Software für Architekturbüros, die vollständig im Büro läuft (eigener Server,
> keine Cloud). Sie durchsucht das Projektarchiv des Büros und führt ein Register der verwendeten Normen.
>
> Büros, die SIA-Normen gekauft oder abonniert haben, möchten ihre eigenen Exemplare darin durchsuchen. Die Texte
> bleiben im Büro, werden nicht weitergegeben und sind nur für die Mitarbeitenden des lizenzierten Büros sichtbar.
> Jeder Treffer nennt Norm, Ausgabe und Seite.
>
> In einem nächsten Schritt möchten wir kurze Antworten auf Fachfragen anbieten, die mit einem KI-Modell aus diesen
> Normtexten zusammengestellt werden, jeweils mit Quellenangabe (Norm, Ausgabe, Ziffer, Seite) und dem Hinweis,
> dass es sich um eine Recherchehilfe und keine Prüfung handelt.
>
> Wir bitten Sie um eine schriftliche Erlaubnis, beziehungsweise um Ihre Bedingungen, für:
>
> 1. das Indexieren der vom Büro lizenzierten SIA-Normen in einer büro-internen Suche,
> 2. das Anzeigen kurzer Textstellen als Suchtreffer mit Quellenangabe,
> 3. die Verwendung dieser Texte als Grundlage für KI-Antworten innerhalb des lizenzierten Büros, mit oder ohne
>    externen KI-Dienst (bitte geben Sie an, ob nur lokal betriebene Modelle zulässig sind).
>
> Gerne erläutern wir Ihnen das Vorgehen in einem kurzen Gespräch und passen es an Ihre Vorgaben an.
>
> Freundliche Grüsse
>
> [Name]
> [Firma, Adresse]
