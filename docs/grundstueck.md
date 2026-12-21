# Grundstück tab

Each project has a **Grundstück** tab (`/projekte/<id>/grundstueck`, board "Idee 15" in the mock). It shows what free
public sources say about the project's parcel: a map, parcel and zone, an ÖREB summary with the official extract as a
PDF, building and surroundings, and links to building data. It is a research aid, not a compliance check: every
section names its source and date, and anything nobody found says **"nicht gefunden"**.

Only project types with the Grundstück part (Architektur, Ingenieur, Immobilien) have this tab, fetch data and
are found by the search fields below. An ended module keeps the stored data readable and fetches nothing new. See
[project-types.md](project-types.md).

## How it works

```
tab opened ──> GET /api/projects/{id}/grundstueck
                 │ no data yet, address changed, or older than 180 days
                 └──> job "site.fetch" (dedupe key = project id) ──> modules/site.py lookup()
                         1. place:    EGRID (if the project has one) or address  -> LV95 coordinates
                         2. parcel:   cadastral web map (number, EGRID, outline)
                         3. ÖREB:     the canton's service for this place -> extract JSON (zone, ES, themes)
                         4. GWR, terrain height, solar, seismic ground class, Bauzonen Schweiz
                         5. four map pictures (Zonen, Luftbild, Lärm, Gefahren), kept on disk
                       ──> table project_site (one row per project, data as JSON + search columns)
```

- The page polls every 3 seconds while the job runs. "Jetzt aktualisieren" fetches again.
- Each source is optional. One that fails or has nothing leaves its section "nicht gefunden" and logs a Hinweis in
  the job (System › Aufgaben). Only "address not found" fails the job.
- Map pictures and ÖREB PDFs live in `DOSSRA_DATA_DIR/site/<project id>/`.
- **ÖREB PDF:** the button fetches the official extract from the canton and keeps it in Dossra with the project
  (download from the tab). Mike decided on 2026-12-21 that Dossra never writes it to the NAS: Dossra's NAS account
  stays read-only.
- **Privacy:** only the project's address, coordinates and EGRID leave the office. Never files or file names.
  `DOSSRA_OUTBOUND_ENABLED=false` turns all of it off (the tab then says so).
- **Who:** everyone who may see the project sees the tab and may refresh it or fetch the PDF.

## Search

Stored values are searchable. They find the files of projects whose parcel matches, so they combine with any other
search term (`zone:W3 Brandschutz`):

| Field | Example | Value from |
|---|---|---|
| `zone:` | `zone:W3` | ÖREB extract, base zoning (type code, or the code in brackets in the legend) |
| `es:` / `empfindlichkeitsstufe:` | `es:II` (also `es:2`) | ÖREB extract, noise sensitivity level |
| `egrid:` | `egrid:CH123456789012` | cadastral web map |
| `parzelle:` | `parzelle:1234` | cadastral web map |
| `baugrundklasse:` | `baugrundklasse:C` | seismic ground classes SIA 261 (BAFU) |

Code: `SITE_FIELDS` in `search/query.py` and `resolve_field()` in `modules/site.py`. Only projects the person may see
count.

## Sources and their terms (checked 2026-12-21)

| Source | Used for | Terms |
|---|---|---|
| geo.admin.ch REST API and WMS (`api3.geo.admin.ch`, `wms.geo.admin.ch`) | address search, parcel, GWR, height, solar, seismic ground class, Bauzonen, map pictures (also noise and hazards) | [General terms of use FSDI](https://www.geo.admin.ch/en/general-terms-of-use-fsdi): free, no key, fair use (~20'000 users a day is fair use), no high-intensity automated querying, cite the source. Dossra asks once per project and caches. |
| Cantonal ÖREB cadastre services (federal extract 2.0) | zone, noise sensitivity level, themes, official PDF | Each canton must offer the service over HTTPS without authentication ([Weisung "Aufruf des Webservice"](https://www.cadastre-manual.admin.ch/dam/de/sd-web/WqC3xqprX0KA/Weisung-OEREB-XML-Aufruf-de.pdf)). The PDF is the official extract. The service for a place is found through the geo.admin.ch layer `ch.swisstopo-vd.stand-oerebkataster` (`oereb_webservice`). |
| Baudaten links (BFS Baupreisindex, KBOB, Amtsblattportal, simap) | the "Baudaten" box | Links only. No values are fetched yet, so none are shown. |

Layers used (`modules/site.py`): `ch.kantone.cadastralwebmap-farbe`, `ch.bfs.gebaeude_wohnungs_register`,
`ch.are.bauzonen`, `ch.bfe.solarenergie-eignung-daecher`, `ch.bafu.gefahren-baugrundklassen`; map pictures only:
`ch.bafu.laerm-strassenlaerm_tag`, `ch.bafu.gefaehrdungskarte-oberflaechenabfluss`; base maps
`ch.swisstopo.pixelkarte-grau` and `ch.swisstopo.swissimage`. Field names of any layer:
`https://api3.geo.admin.ch/rest/services/api/MapServer/<layer>`.

**Not yet checked against the live services.** The build container could not reach geo.admin.ch, so the code was
written from the published interfaces and tested with recorded-shape answers (`backend/tests/geo_fake.py`). On the
first real install, open the tab of one project and check the job log (System › Aufgaben, `site.fetch`): a source
that says "nichts gefunden" for a place where it should have data needs its layer or field name fixed in
`modules/site.py`.

**Not queryable (checked live 2026-12-21 by another thread):** road noise, earthquake zones
(`ch.bafu.gefahren-gefaehrdungszonen`) and the surface-runoff hazard map answer a point query with HTTP 400 "No GeoTable
was found". The tab shows noise and hazards as map pictures only, and the seismic ground class instead of the
earthquake zone. Cantonal hazard maps, rail noise, ISOS and contaminated sites come from the data modules
(docs on Daten aus Bund und Kantonen).

## Known gaps

- Ausnützung (AZ) and building height are set in the municipality's building rules, not in the ÖREB data. The tab
  links the rules document from the extract instead of a value.
- Noise levels and the earthquake zone are not shown as values (see above); cantonal hazard maps come from the data modules.
- Baudaten values (index figures, nearby building applications, tenders) are links for now.

## Tests

- `backend/tests/test_geo.py`: lookup and ÖREB parsing against the fake services (no network, no database).
- `backend/tests/test_site_api.py`: API, job, cache, PDF, visibility, outbound off (needs `DOSSRA_TEST_DATABASE_URL`).
- `backend/tests/test_search_quality.py`: `zone:` and `es:` in the search.
- `web/src/pages/projects/grundstueck.test.tsx`: the tab against a fake server.
