# Daten aus Bund und Kantonen (data modules)

Public data from federal and canton sources, as modules the office switches on and off (board "Idee 17").
Page: **System › Funktionen › Daten aus Bund und Kantonen** (`/admin/funktionen/daten`, admins only).

## What there is

| Module | Parts (default on unless noted) |
| --- | --- |
| **Schweiz** (base module) | Baugesuche und Bewilligungen, Ausschreibungen (simap.ch), Gebäuderegister (GWR), Ortsbilder und Inventare (ISOS, IVS, BLN), Gefahren/Lärm/Altlasten, Karten und 3D, Sonne/Radon/Erdbeben, Gemeindezahlen (off), Klima (off) |
| **Kanton Schwyz** (pilot) | Zonen und Bauvorschriften, Grundstücke, Umwelt, Denkmal und Archäologie, Amtsblatt, Förderung (off) |

Other cantons are listed as "folgt" until someone builds their module.

## Rules

- A part is used only when **it and its module** are on. Switching a module off keeps the parts' own switches.
- **Off = not queried, nothing stored.** Switching a part off deletes its stored entries (`data_item`).
- Parts marked **eigene Suche** get a value in the search filter "Art" and their own result group in search.
  - `feed` parts (now: simap.ch tenders) are fetched by the job `daten.fetch` and stored; search reads only the
    stored entries, so a search sends nothing out of the office.
  - `link` parts (GWR, Grundstücke, Zonen, Inventare) show one line of links that carry the search text to the
    Grundstücke page or to map.geo.admin.ch. The office person clicks; Dossra does not send the query itself.
- `later` parts are used per parcel on the Grundstück tab and the maps; `pending` parts are not queried at all until
  access is cleared.
- Other code asks `geodata.is_enabled(session, "ch.gwr")` before it queries the source of a part.
  For several keys, or in a job, take `on = geodata.checker(session)` once and ask `on("ch.gwr")`.
- Every canton has a switch, also one without a module yet (key `zh`): it stops parcel and ÖREB lookups there. The
  licence decides first: an unlicensed canton is off whatever its switch says ([licensing.md](licensing.md)). The
  canton switches are on the module's settings page, `/admin/lizenz/architektur`.
- `DOSSRA_OUTBOUND_ENABLED=false` stops every fetch; the part shows why.

## Jobs

| Job | When | What |
| --- | --- | --- |
| `daten.fetch_all` | daily 09:00 (Swiss time), on System › Aufgaben | enqueues `daten.fetch` for every feed part that is on |
| `daten.fetch` | after `fetch_all`, when a part or canton is switched on, or "Jetzt abfragen" | reads one source, stores its entries, keeps one year |

simap.ch is asked for publications of the last 60 days whose order address is in a canton that is switched on
(`orderAddressCantons`), at most 15 pages of 20. Nothing else is sent.

## Access terms, checked per source (December 2026)

Every part shows its access type and, when clicked, what the terms say and a link to them.

| Access | Sources | What the terms say |
| --- | --- | --- |
| Download, offen | swisstopo, BFS GWR (public data, level A), BFS figures, MeteoSwiss | free use, also commercial, with source ("© swisstopo", "BFS") |
| Nur Kartendienst | Kanton Schwyz WMS/WFS, AV map service | free of charge, cite the source ("Amtliche Vermessung Schweiz"); owners only through the canton's own lookup |
| Fair use | geo.admin.ch services, simap.ch | free, no registration; no bulk scraping. simap: show unchanged, apart from own texts, with "keine amtliche Publikation" |
| Anfrage nötig | Amtsblatt SZ (amtsblatt.sz.ch) | no interface and no rules for automated access: ask the Staatskanzlei first |

Sources: [FSDI terms](https://www.geo.admin.ch/en/general-terms-of-use-fsdi),
[swisstopo OGD](https://www.swisstopo.admin.ch/ogd-conditions),
[BFS GWR](https://www.bfs.admin.ch/de/administrative-daten-gwr),
[SZ Geobasisdaten](https://www.sz.ch/public/upload/assets/8203/Nutzungsbestimmungen_Geobasisdaten_Kanton.pdf),
[SZ Amtsblatt](https://www.sz.ch/kanton/amtsblatt.html/8756-8757-10020),
[simap API spec](https://www.simap.ch/api/specifications/simap.yaml).

## Adding a part or a canton

1. Read the source's terms. Write down in one or two sentences what they allow and where you read it.
2. Add a `Part` in `backend/src/dossra/geodata/catalog.py` (key `<module>.<name>`, never renamed later), with
   `access`, `terms`, `terms_url` and `mode`. A canton is a `Module` with `canton="XX"` and its parts; it then drops
   out of the "Weitere Kantone" list by itself.
3. For `mode="feed"`: write `fetch_<name>(cantons) -> list[Entry]` in `geodata/fetchers.py`, register it in
   `FETCHERS`, and add a note to `NOTES` if the terms ask for one. Send only what the source needs.
4. Tests in `backend/tests/test_geodata.py`: feed the fetcher a recorded answer through `httpx.MockTransport`;
   never call the real source in tests.

No migration is needed: switches are stored by key in `data_setting`, entries in `data_item`.
