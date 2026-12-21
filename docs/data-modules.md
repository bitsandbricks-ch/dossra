# Daten aus Bund und Kantonen (data modules)

Public data from federal and canton sources, as modules the office switches on and off (board "Idee 17").
Page: **System › Funktionen › Daten aus Bund und Kantonen** (`/admin/funktionen/daten`, admins only).

## What there is

| Module | Parts (default on unless noted) |
| --- | --- |
| **Schweiz** (base module) | Baugesuche und Bewilligungen (Amtsblattportal, jetzt SZ), Ausschreibungen (simap.ch), Gebäuderegister (GWR); per project: Ortsbilder und Inventare (ISOS, KGS, IVS, BLN, UNESCO), Naturgefahren und Baugrund (Gefahrenkarten, Baugrundklassen), Belastete Standorte (Kantone, öV, Militär, Flugplätze), Zonen und Überlagerungen (Nutzungsplanung), Bahnlärm; Karten und 3D, Sonne/Radon/Erdbeben, Gemeindezahlen (off), Klima (off) |
| **Kanton Schwyz** (pilot) | Zonen und Bauvorschriften, Grundstücke, eigene Auszüge vom Kanton (upload per parcel, [grundstuecke.md](grundstuecke.md)), Amtsblatt (Planauflagen, later), Förderung (off); per project: Umwelt (Gewässerschutz, Gewässerraum, Waldabstand, Planungszonen), Denkmal und Archäologie |
| **Kanton Uri** | Grundstücke, eigene Auszüge vom Kanton, Amtsblatt (request needed, PDF only); per project: Umwelt (Gewässerschutz, Waldabstand, Planungszonen), Denkmal und Archäologie |
| **Kanton Luzern** | Grundstücke, eigene Auszüge vom Kanton, Amtsblatt (request needed); per project: Umwelt (Gewässerschutz, Planungszonen), Denkmal und Archäologie |
| **Kanton Obwalden** | Grundstücke, eigene Auszüge vom Kanton; per project: Umwelt (all four topics) |
| **Kanton Nidwalden** | Grundstücke, eigene Auszüge vom Kanton; per project: Umwelt (all four topics) |
| **Kanton Zürich** | Grundstücke, eigene Auszüge vom Kanton; per project: Umwelt (all four topics), Denkmal und Archäologie |
| **Kanton Aargau** | Grundstücke, eigene Auszüge vom Kanton, Denkmal (later), Amtsblatt (request needed); per project: Umwelt (Gewässerschutz, Gewässerraum, Planungszonen) |
| **Kanton Glarus** | Grundstücke, eigene Auszüge vom Kanton, Amtsblatt (request needed); per project: Umwelt (Gewässerschutz, Gewässerraum, Waldabstand), Denkmal und Archäologie |
| **Kanton Zug** | Grundstücke, eigene Auszüge vom Kanton, Denkmal (later); per project: Umwelt (all four topics) |
| **Kanton Graubünden** | Grundstücke, eigene Auszüge vom Kanton, Denkmal und Archäologie (later); per project: Umwelt (Gewässerschutz, Waldabstand, Planungszonen) |

Other cantons are listed as "folgt" until someone builds their module.

## Rules

- A part is used only when **it and its module** are on. Switching a module off keeps the parts' own switches.
- **Off = not queried, nothing stored.** Switching a part off deletes its stored entries (`data_item`).
- Parts marked **eigene Suche** get a value in the search filter "Art" and their own result group in search.
  - `feed` parts (now: simap.ch tenders, building applications from the Amtsblattportal) are fetched by the job `daten.fetch` and stored; search reads only the
    stored entries, so a search sends nothing out of the office.
  - `site` parts (now: Ortsbilder und Inventare, Naturgefahren und Baugrund, Belastete Standorte, Zonen und Überlagerungen, Bahnlärm) look up what lies at each **project's address** and store one entry
    per hit, see [Site parts](#site-parts-what-lies-at-the-project-address) below.
  - `link` parts (GWR, Grundstücke, Zonen) show one line of links that carry the search text to the
    Grundstücke page. The office person clicks; Dossra does not send the query itself.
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
| `daten.fetch_sites` | weekly, Monday 05:00 (Swiss time) | enqueues `daten.fetch` for every site part that is on |
| `daten.fetch` | after `fetch_all`/`fetch_sites`, when a part or canton is switched on, or "Jetzt abfragen" | reads one source, stores its entries (feeds keep one year; site parts replace all hits of the part) |

simap.ch is asked for publications of the last 60 days whose order address is in a canton that is switched on
(`orderAddressCantons`), at most 15 pages of 20. Nothing else is sent.

The Amtsblattportal is asked daily for building applications of the last 60 days, in the cantons that are switched on
and listed in `AMTSBLATT_CANTONS` (for example Schwyz: tenant `kabsz`, sub-rubric `BA-SZ05`). Only the list is read (title, office, date, number), never the publication text with the names
of applicants and owners. Expired publications drop out with the next run. To add a canton, add its tenant and
sub-rubric to `AMTSBLATT_CANTONS` in `geodata/fetchers.py`.

## Site parts: what lies at the project address

A site part answers "which of our projects lie in an ISOS site, a hazard zone, a contaminated site, …". Code:
`backend/src/dossra/geodata/sites.py`.

```
daten.fetch (site part)
  1. projects that are not archived and have an address or EGRID
  2. place: EGRID (middle of the parcel) or address -> LV95 point, via geo.admin.ch
  3. the part's check asks its source what lies in a small square around the point
  4. one data_item per hit (external_id = "<project id>:<feature>", data.project_id); old hits are replaced
```

- **Who sees a hit:** only people who may see the project (`modules/projects.visible_query`). Member-only projects stay
  hidden from everyone else, also in these groups.
- **What leaves the office:** the project's address (or EGRID) and its coordinates. No file names, no people.
- **Address point, not parcel.** The check looks at ±30 m around the address point (geodienste.ch: a few metres
  around it). A hit means "at or next to the address"; no hit is not proof that the parcel is clear. The result
  group says so under its entries.
- **Never stored:** owner or applicant names, photographers, pictures. Only what identifies the object (number,
  name, category, status) and a link to the official source.
- **Fair use:** each run locates every project once per part. geodienste.ch calls are spaced 6.5 s apart (its limit is
  10 requests a minute), so 100 projects take about 11 minutes per geodienste.ch part. The run is weekly.

### Layers checked live (21.12.2026)

The build container reaches `api3.geo.admin.ch`, so these were tried against the real service. Layers whose
`layersConfig` says `tooltip: false` cannot be asked per point (identify answers HTTP 400 "No GeoTable"):
Erdbebenzonen (`ch.bafu.gefahren-gefaehrdungszonen`), road noise (`ch.bafu.laerm-strassenlaerm_*`) and surface
runoff (`ch.bafu.gefaehrdungskarte-oberflaechenabfluss`). They stay map-only. ISOS answers nothing for a point
inside a site but does for a small envelope, which is why every check asks with an envelope.

geodienste.ch, opendata.swiss and amtsblattportal.ch are **not** reachable from the build container. Their answers in
`backend/tests/data/geodata/` were recorded through a browser on 21.12.2026. The first real run on an office install
is the live test: look at the part's status line on the System page and the `daten.fetch` job log.

## Access terms, checked per source (December 2026)

Every part shows its access type and, when clicked, what the terms say and a link to them.

| Access | Sources | What the terms say |
| --- | --- | --- |
| Download, offen | swisstopo, BFS GWR (public data, level A), BFS figures, MeteoSwiss | free use, also commercial, with source ("© swisstopo", "BFS") |
| Nur Kartendienst | Kanton Schwyz WMS/WFS, AV map service | free of charge, cite the source ("Amtliche Vermessung Schweiz"); owners only through the canton's own lookup |
| Fair use | geo.admin.ch services, simap.ch | free, no registration; no bulk scraping. simap: show unchanged, apart from own texts, with "keine amtliche Publikation" |
| Fair use | geodienste.ch (cantonal hazard maps, contaminated sites, zoning plans) | see the table below: free per canton, cite the canton; max 10 WMS/WFS requests a minute |
| Anfrage nötig | (none at the moment) | Amtsblatt SZ was listed here until 21.12.2026; it runs on the Amtsblattportal, whose API and AGB allow automated use |

### Building data sources (checked 21.12.2026)

| Source | Licence / terms | Citation | Fair use / limits | Used? |
| --- | --- | --- | --- | --- |
| geo.admin.ch layers: ISOS (BAK), KGS inventory (BABS), IVS (ASTRA), BLN (BAFU), UNESCO (BAK), seismic ground classes (BAFU), rail noise (BAV), contaminated sites of transport, army and airfields (BAV, VBS, BAZL) | [FSDI terms](https://www.geo.admin.ch/en/general-terms-of-use-fsdi): free, no key; `layersConfig` marks all of them `chargeable: false` | "Quelle: <office>, geo.admin.ch" (attribution per layer) | fair use; an app with ~20'000 users a day is fair use; no high-intensity automated querying | yes |
| geodienste.ch Gefahrenkarten (MGDM 166.1) | per canton: "Frei erhältlich", "Freie Nutzung. Quellenangabe ist Pflicht" (most cantons), no contract | "Kanton XX, geodienste.ch" | [Betriebsbestimmungen](https://www.geodienste.ch/terms-of-use): WMS/WFS 10 requests a minute; no bots with high intensity; desktop apps are fair use | yes, except UR and FL (commercial use only with permission), BS (Im Aufbau) |
| geodienste.ch Kataster der belasteten Standorte (MGDM 116.1) | "Frei erhältlich" in all 26 cantons, "Freie Nutzung" (NW, OW, SG, VD: "keine Angabe") | "Kanton XX, geodienste.ch" | as above | yes |
| geodienste.ch Nutzungsplanung (MGDM 73.1) | "Frei erhältlich", "Freie Nutzung. Quellenangabe ist Pflicht" | "Kanton XX, geodienste.ch" | as above | yes, except ZH, GL, TI ("Im Aufbau") |
| Amtsblattportal (SECO), building applications of cantons on the portal (SZ: rubric BA-SZ05) | [AGB 07.06.2024](https://www.amtsblattportal.ch/static/agb_de.pdf) 3.1–3.3: API offered for data transfer; personal and commercial use allowed; cite the source; must not look like an official publication ("Dies ist keine amtliche Veröffentlichung …"); personal data per Art. 11 Abs. 3 VSHAB | "Quelle: Amtsblattportal / Amtsblatt des Kantons XX" | no fixed limit stated; daily fetch of one canton's rubric | yes, without names of applicants or owners |
| Road noise (BAFU), Erdbebenzonen SIA 261, surface runoff | free, but not queryable per point | – | – | no: map only (Grundstück tab) |

Per-canton terms links are listed on each geodienste.ch topic page (Gefahrenkarten, KbS, Nutzungsplanung) under
"Informationen pro Kanton". The Schwyz hazard map is under the AWN open-data licence, its contaminated sites under the
AFU open-data licence (both "Freie Nutzung. Quellenangabe ist Pflicht").

Sources: [FSDI terms](https://www.geo.admin.ch/en/general-terms-of-use-fsdi),
[swisstopo OGD](https://www.swisstopo.admin.ch/ogd-conditions),
[BFS GWR](https://www.bfs.admin.ch/de/administrative-daten-gwr),
[SZ Geobasisdaten](https://www.sz.ch/public/upload/assets/8203/Nutzungsbestimmungen_Geobasisdaten_Kanton.pdf),
[SZ Amtsblatt](https://www.sz.ch/kanton/amtsblatt.html/8756-8757-10020),
[simap API spec](https://www.simap.ch/api/specifications/simap.yaml).

## Per canton: what is allowed (checked 21.12.2026)

Order of work: SZ, UR, LU, OW, NW, ZH, AG, GL, ZG, GR. "Umwelt" is one check for all cantons
(`check_umwelt` in `geodata/sites.py`): a canton joins by an entry in `UMWELT_TOPICS`. geodienste.ch lists what each
canton offers at <https://geodienste.ch/info/services.json> (fields `publication_wms`, `opendata_terms_wms`).

| Canton | Building applications | Geodata terms | Umwelt topics on geodienste.ch |
| --- | --- | --- | --- |
| SZ | Amtsblattportal `kabsz`, `BA-SZ05` | [Open data licence](https://geodienste.ch/pdfs/SZ/planerischer_gewaesserschutz/portrayal/Open%20Data%20Lizenz%20AFU.pdf): also commercial, cite the source | all four |
| UR | not on the portal, gazette is PDF only | [GIS Uri terms, June 2024](https://documents.lisag.ch/PDF/Nutzungsbestimmungen/Nutzungsbestimmungen_GIS_Uri.pdf): open government data, also commercial, "Quelle: Lisag AG". geodienste.ch still restricts the **hazard maps** of UR to non-commercial use, so they are not queried | no Gewässerraum yet |
| LU | not on the portal | [Terms](https://geoportal.lu.ch/geodaten/nutzungsbedingungen): open data also commercial, cite "© <Jahr>, rawi Kanton Luzern"; restricted data needs a permit | no Gewässerraum, no Waldabstandslinien |
| OW | `kabow`, `BA-OW05` | [GIS Daten AG](https://www.gis-daten.ch/downloads/public/Richtlinien_Weisungen/Nutzungsbestimmungen_Geodaten_und_Geodienste.pdf): commercial use needs written permission, no continuous automated extraction. Mike decided on 22.12.2026 to use the data; we ask per project or parcel only, never in bulk | all four |
| NW | `kabnw`, `BA-NW05` | as OW | all four |
| ZH | `kabzh`, `BP-ZH01` | "Freie Nutzung" on geodienste.ch; "open use" on opendata.swiss; [open geodata](https://www.zh.ch/de/politik-staat/opendata/offene-geodaten.html): free of charge, anyone may use it | all four |
| AG | not on the portal | "Freie Nutzung. Quellenangabe ist Pflicht" on geodienste.ch, "open use" on opendata.swiss for the heritage layers | no Waldabstandslinien |
| GL | not on the portal | [OGD terms](https://geodienste.ch/pdfs/GL/planerischer_gewaesserschutz/portrayal/ktgl-ogd-geo-20260622.pdf): also commercial, cite the source | no Planungszonen |
| ZG | `kabzg`, `BP-ZG10` | [Terms](https://zg.ch/de/planen-bauen/geoinformation/geoinformationen-nutzen/nutzungsbedingungen): also commercial, "Quelle: GIS Kanton Zug" | all four |
| GR | `kabgr` has `AA-GR10`, but no entries in 60 days | "Freie Nutzung. Quellenangabe ist Pflicht" on geodienste.ch. geo.gr.ch refused our requests, so its own terms are not read yet | no Gewässerraum |

The Schwyz heritage check reads the canton's WFS (`https://map.geo.sz.ch/mapserv_proxy`, layers
`ch.sz.a133a.kantonales_schutzinventar` and `ch.sz.a152a.archaeologische_fundstellen.flaeche`). `wfs.geo.sz.ch` only
redirects to the list of layers. The inventory gives a number and a PDF sheet, no name of the building.

The Uri heritage check reads the canton's WFS (`https://geo.ur.ch/wfs`): the inventory UR063 as points, lines and
areas, plus `weitere:archaeologische_funderwartungsgebiete`. The server takes one type per request. `wfs_features()`
in `geodata/sites.py` is the shared reader for such services.

The Luzern heritage check asks the canton's open ArcGIS server (`https://public.geo.lu.ch/ogd/rest/services/managed`):
`BILUKDVX_COL_V4_MP` (Denkmalverzeichnis and Bauinventar) and `ARCHFSTL_DS_V1_MP` (archaeology). The number in the
service name is its version: when the canton publishes a new one, change `LU_INVENTORY` in `geodata/sites.py`.

The Zürich heritage check reads `https://maps.zh.ch/wfs/OGDZHWFS`: dataset 368 (protected monuments, as points) and 87
(archaeological zones). The inventory areas (517) are left out: they carry only internal codes.

Aargau has WMS layers for heritage (`https://wms.geo.ag.ch/public/ch_ag_geo_ka_denkmalschutzobj/wms` and
`…/ch_ag_geo_ka_bauinventarobj/wms`). On 22.12.2026 the canton had switched the server off over the holidays, so
`ag.denkmal` is still "later".

The Glarus heritage check reads `https://wfs.geo.gl.ch/` (WFS 1.1.0): monuments as points and areas, and archaeological
zones. "im Verzeichnis" and "im Inventar" follow the date fields `verzeichnis` and `inventar` of the canton.

Zug has a WFS for heritage (`https://services.geo.zg.ch/ows/Denkmaeler`), but the canton's firewall refused our requests
on 22.12.2026. Ask the GIS team of the canton before building `zg.denkmal`.

A new canton starts with `_canton(...)` in `catalog.py`: it adds the parts every canton has (parcels, own exports,
Umwelt), and `extra` takes the rest.

## Adding a part or a canton

1. Read the source's terms. Write down in one or two sentences what they allow and where you read it.
2. Add a `Part` in `backend/src/dossra/geodata/catalog.py` (key `<module>.<name>`, never renamed later), with
   `access`, `terms`, `terms_url` and `mode`. A canton is a `Module` with `canton="XX"` and its parts; it then drops
   out of the "Weitere Kantone" list by itself.
3. For `mode="feed"`: write `fetch_<name>(cantons) -> list[Entry]` in `geodata/fetchers.py`, register it in
   `FETCHERS`, and add a note to `NOTES` if the terms ask for one. Send only what the source needs.
   For `mode="site"`: write `check_<name>(client, place, pause) -> list[Entry]` in `geodata/sites.py` (use
   `identify()` for geo.admin.ch layers, `feature_info()` for geodienste.ch, `wfs_features()` for a canton's own WFS), build entries with `_entry()`, and
   register it in `CHECKS` and `NOTES`. Store no names of people.
4. Tests in `backend/tests/test_geodata.py` (feeds) and `test_geodata_sites.py` (site parts): feed a recorded
   answer (`backend/tests/data/geodata/`) through `httpx.MockTransport`; never call the real source in tests.

No migration is needed: switches are stored by key in `data_setting`, entries in `data_item`.
