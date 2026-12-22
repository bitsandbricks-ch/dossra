# Grundstücke: parcel and building search

Module "Grundstücke und Gebäude" (mock board **Idee 16**). Page `/grundstuecke`, API `/api/grundstuecke`,
code in `backend/src/dossra/modules/parcels.py` (register, search, Excel) and `modules/parcels_online.py` (lookups),
web in `web/src/pages/parcels/`.

## What it does

- Search by **address** (`Lindenstrasse 12 Oberägeri`), **parcel** (`Oberägeri 1234`, `Parzelle 877`),
  or only the number (`877`, `877 SZ`, see below), **E-GRID** (`CH607465170666`), **building ID** (`EGID 190123456`, or any bare number with 6+ digits) or
  **coordinate** (LV95 `2'687'450, 1'220'310` or WGS84 `47.136, 8.618`).
- Filters (pills under the search field, values in the address): `kanton=ZG,SZ`, `gemeinde=Oberägeri`,
  `zone=W2,W3`, `flaeche=800-2000`, `baujahr=1950-1980` (any building on the parcel), `projekt=mit|ohne`
  ("Mit Projekt von uns": a visible project with the same E-GRID; member-only projects stay hidden).
- List or map, "Als Excel" (same filters, sheet "Quellen" with the sources). In the list, the parcel name opens its
  page (a parcel not stored yet is fetched first); a click elsewhere in the row selects it for the side card. A parcel
  stored from the map or the list shows up in the list and the count right away, without reloading the page.
- **Map:** from zoom 17 it loads every parcel in view with address, area, year and dwellings
  (`GET /api/grundstuecke/karte`, read live, not stored). A click adds the parcel to the register
  (`POST /api/grundstuecke/holen`) and selects it.
- Right column: summary (zone, area, main building, ÖREB, our project), **Alle Daten** opens the parcel's own page
  `/grundstuecke/<id>` (`ParcelPage.tsx`), with or without a project. The page has all GWR buildings and one section per
  data module (see below). **Neues Projekt hier** (admins)
  opens the project form pre-filled (`/projekte/neu?adresse=&gemeinde=&kanton=&egrid=`).
- Grundbuch card: Grundbuchblatt, a link to the canton's official owner lookup, and land-register extracts
  ("Grundbuchauszug" in the file name) already filed in the project's folders, only those the person may open on the NAS.

## Parcel numbers

A parcel number is only unique within a municipality (and not even there after mergers, e.g. Mendrisio).

- `Ingenbohl 877`: when the register does not have exactly this parcel, Dossra asks geo.admin.ch. One match in that
  municipality is fetched and stored.
- `877`, `877 SZ`, or a place that is no municipality (`Brunnen 877`): Dossra shows the stored parcels and below them the matches in the public
  registers (`online.candidates`). **Nothing is stored until the person picks one**, which searches its E-GRID.
  This makes one request to geo.admin.ch per search, also when a stored parcel has the same number.
- geo.admin.ch returns at most 50 matches per request. Then the page asks for a canton (filter or `877 SZ`) or the
  municipality. The Kanton filter always offers all 26 cantons.
- Numbers match whole: a stored `1877` is no hit for `877`.

## Places

`Brunnen`, `Ingenbohl` or `Buchs SG` lists the stored parcels that match, then every parcel in an 800 m square around
the centre of the place (`parcels_of_place`), with address, area and year. Filters, "Weitere laden" and Excel work on all
of them.

- **Why not the whole municipality:** geo.admin.ch [blocks clients](https://docs.geo.admin.ch/access-data/identify-features.html)
  that export a layer with many requests, and its paging (`offset`) repeats and skips parcels (checked 2026-12-21:
  1005 rows, 622 different ones). One square is at most ten requests and complete in a village. In a town centre some can
  be missing, and the page says so. Further out: type the number, or zoom in on the map.
- Rows are not stored (`id` null) and kept in memory for 15 minutes. Opening one stores it (`POST /holen`) with its zone
  and ÖREB data. So a zone filter only finds parcels that are stored. A large parcel at the
  edge can lack address and year in the list, when its building stands outside the square.
- Same name in several cantons: a municipality wins, then the village with its own postcode; the others are links.

## The data modules on a parcel's page

`GET /api/grundstuecke/{id}/daten`, code in `backend/src/dossra/modules/parcel_data.py`.

- **Site checks** (inventories, hazards, ...; `geodata/sites.py`): the first visit starts the job `parcel.checks`,
  which asks each source for the parcel's point and keeps the answer in the table `parcel_check`. The page polls
  until it is done. Answers are asked again after 30 days, a source that failed after an hour, or with "Jetzt
  aktualisieren".
- **Feeds** (tenders, building applications; `geodata/fetchers.py`): read from what the daily job stored. Tenders are
  shown for the canton, building applications for the municipality with the parcel's own address first.
- Switches in System › Funktionen › Daten aus Bund und Kantonen apply: a part that is off is not asked, and its stored
  answers are deleted.

"Nicht gefunden" means Dossra asked and found nothing. Where a source is not read for the canton (`NOT_READ` in
`geodata/sites.py`, `AMTSBLATT_CANTONS` in `geodata/fetchers.py`), the page says that instead.

To show another data part, add its key to `SECTIONS` in `parcel_data.py`. A new section also needs an entry in `MODULES`
(`web/src/pages/parcels/cards.tsx`) and its official links in `ParcelPage.tsx`.

## Rules

- **No owner names, ever.** They are personal data. Dossra neither fetches nor stores them; `parcels.upsert` refuses
  owner fields. The owner lookup is a link per canton in `backend/src/dossra/data/grundbuch_links.json`.
- Every row says where it comes from (`source`, `fetched_at`). It is a research aid, not a binding extract: the
  land register and the ÖREB extract are binding.
- System › Funktionen has a switch "Grundstücke und Gebäude" (area `parcels`; on in the presets Architektur, Ingenieur, Immobilien). Off hides the page and the rail item.
- Only what the person typed (or a point derived from it) leaves the office. `DOSSRA_OUTBOUND_ENABLED=false` turns
  all lookups off; the register keeps working. Once System › Funktionen (Idee 17) is merged, its switches
  (`ch.gwr`, `<kanton>.grundstuecke`) are checked before each lookup.

## Where the data comes from (access terms checked 2026-12-21)

| Data | Source | Terms |
|---|---|---|
| Address and parcel search, parcel number, E-GRID, outline | geo.admin.ch API (SearchServer, layer `ch.kantone.cadastralwebmap-farbe`, cantonal cadastral survey) | Free, no key, fair use, cite the source ([terms](https://www.geo.admin.ch/en/general-terms-of-use-fsdi)). No mass downloads: Dossra looks up one parcel at a time and caches it. The map reads only the section on screen, at most 2 km wide, after it stops moving. |
| Buildings: EGID, address, year, dwellings, heating | Federal building register GWR, layer `ch.bfs.gebaeude_wohnungs_register` | Public level-A GWR data: free to use with source ([BFS](https://www.bfs.admin.ch/de/administrative-daten-gwr)). |
| Zone, noise level, official area, other restrictions | The canton's ÖREB cadastre (found via `ch.swisstopo-vd.stand-oerebkataster`) | Public by law; ZG: free incl. commercial use, cite "GIS Kanton Zug" ([terms](https://zg.ch/de/planen-bauen/geoinformation/geoinformationen-nutzen/nutzungsbedingungen)). |
| Fallback zone name | `ch.are.bauzonen` (harmonised building zones) | geo.admin.ch terms. |
| Owner | **not fetched**: link to ZugMap (ZG, free, non-binding) or the SZ land register office | Binding owner lists cost a fee at the land register (Art. 970 ZGB). |
| Map background "geo.admin.ch" (default) | `wmts.geo.admin.ch` pixelkarte-grau + parcel boundaries `ch.kantone.cadastralwebmap-farbe` from zoom 15 | geo.admin.ch terms, "© swisstopo". |
| Map background "OpenStreetMap" (`karte=osm`) | `tile.openstreetmap.org` | [Tile usage policy](https://operations.osmfoundation.org/policies/tiles/): attribution "© OpenStreetMap-Mitwirkende", only visible tiles, no prefetching, best effort. Fine for an office; if it is ever blocked, switch back to geo.admin.ch. |

The HTTP calls are in `backend/src/dossra/geo/` (shared with the Grundstück tab). A parcel is cached in the tables
`parcel` and `parcel_building`; a search that finds nothing in the register looks the one parcel up online and stores
it (parcel numbers: see "Parcel numbers"). "Aktualisieren" (`POST /api/grundstuecke/{id}/aktualisieren`) fetches it again.

## Exports from the canton, per parcel

Card **Importe vom Kanton** on the parcel's page: anyone signed in uploads a file the office got from the canton. Code:
`modules/parcel_imports.py`, table `parcel_import`, API `/api/grundstuecke/{id}/importe`.

- **Where the file goes:** `DOSSRA_DATA_DIR/parcels/<parcel id>/`, never the NAS. Everyone who is signed in sees it,
  like the parcel itself. The uploader or an admin can delete it.
- **Which parcel:** the one whose page is open. PDF and ÖREB extracts are refused when they name only other E-GRIDs.
  Geodata must have something on this parcel: an area around its middle point, a point or line within 30 m, or its
  E-GRID as a value.
- **Formats:** PDF with text, ÖREB extract as JSON, GeoJSON, GeoPackage (LV95; GeoJSON also WGS84). To add one, write a
  reader and add it to `READERS`.
- **No owner data:** land-register extracts, scans without text and geodata with owner fields are refused. File those
  in the project folder on the NAS.
- **Cantons:** only where the catalogue (`geodata/catalog.py`) has a part `<canton>.importe`, which is added once the
  canton's terms are checked. Now: SZ. Switching the part off stops new uploads; files already imported stay.

## Add a canton's owner lookup

Add an entry to `backend/src/dossra/data/grundbuch_links.json`:

```json
"LU": {"label": "Eigentümerauskunft Kanton LU öffnen", "url": "https://...", "note": "free / binding / fee"}
```

Use only the canton's official page. Without an entry the card says to ask the land register office.

## Demo data

`demo-data/generate.py` writes about 60 invented parcels into `seed.json` (E-GRIDs `CH9…`, EGIDs `9000…`, real
municipalities only), one per demo project (which gets that E-GRID). `dossra seed` loads them.

## Tests

`backend/tests/test_parcels.py` (no database: query reading, geometry, lookup against recorded geo.admin.ch answers),
`backend/tests/test_grundstuecke_api.py` (Postgres, `DOSSRA_TEST_DATABASE_URL`), `web/src/pages/parcels/parcels.test.tsx`.
