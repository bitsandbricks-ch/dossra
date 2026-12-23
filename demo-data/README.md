# Dossra demo data

A fake NAS share for testing Dossra, for a made-up office, **Muster Architektur AG**.

The office, its projects, clients, partners, people, firms, documents, photos and plans are all
invented. Only the municipalities and cantons are real, so address and canton features can be
tested. Every file says `DEMODATEN` in its footer, first line, metadata or image caption. No SIA
norm text is included.

## Build it

```bash
pip install -r demo-data/requirements.txt
python3 demo-data/generate.py --zip
```

It takes about 30 seconds and is deterministic. The output goes to `demo-data/out/` (git-ignored):

| Path | What it is |
| --- | --- |
| `Dossra-Demo/` | The share. Copy it onto the NAS as is. |
| `Dossra-Demo.zip` | The same share, plus `_dossra/` with the three files below. |
| `seed.json` | Projects, users, project roles and access rules for `dossra seed demo-data/out/seed.json` |
| `norm-register.csv` | Register rows for `dossra seed-norms demo-data/out/norm-register.csv` (columns `code,edition,title,publisher,status,viewer_url,topics,keywords,pack,full_text_url,file_path,deadline,text_indexed`; `text_indexed=ja` loads the entry's text into the index) |
| `manifest.json` | One entry per file: path, project, kind, date, `needs_ocr`, `restricted_to_groups`, `expected_terms`, `text_source`, `edge_case` |

`expected_terms` are checked against each file's real text when the generator runs, so every term
occurs in the file. `text_source` says where that text is: `text_layer` (PDF text, Office, CSV, IFC),
`ocr` (scan-only PDF, terms are what OCR should find), `exif` (JPG metadata, ASCII so umlauts are
written as ae/oe/ue) or `none` (no searchable text, terms empty).

## What's in the share

About 400 files, 15 MB.

```
Dossra-Demo/
  Projekte/
    0901_Gasthaus_Seeblick_Instandsetzung/ archived, 2009, public client, heritage
    1402_Besucherzentrum_Waldpfad/         archived, timber pavilion with shingles
    1701_Schulhaus_Mattli_Erweiterung/     archived, timber school extension
    1703_Wohnueberbauung_Seeweg_Brunnen/   archived, masonry MFH
    2003_MFH_Sonnmatt_Brunnen/             done, 11 flats, fibre-concrete facade
    2205_MFH_Lindenhof_Oberaegeri/         done (ZG), solid timber
    2402_Doppelkindergarten_Feld_Brunnen/  done, with a partner office (external group can see it)
    2404_Bankfiliale_Dorfplatz_Umbau/      done, site management only
    2406_EFH_Bergsicht_Sedrun/             active (GR), design phase only
    2503_MFH_Obstgarten_Oberarth/          active, under construction, handover Jan 2027
      01_Akquise 02_Vorprojekt 03_Bauprojekt 04_Bewilligung 05_Ausschreibung
      06_Ausfuehrung 07_Protokolle 08_Fotos 09_Plaene
    _Diverses/                           edge cases (see below)
  _Office/
    Personal/        only group buero-leitung
    Finanzen/        only buero-leitung and administration
    Vorlagen/ Administration/
  Normen/TEST-Normen/                    invented demo norms, NOT SIA
```

File types:

- **PDF with text**: building descriptions, fire safety concepts, permit applications, meeting minutes,
  a 7-page bill of quantities, A3 floor plans with room names and areas.
- **Scanned PDF with no text layer** (27): building permits with a received stamp, invoices,
  delivery notes. These test OCR.
- **DOCX, XLSX, PPTX**: fee offers, contracts, cost estimates by BKP, bid comparisons, schedules,
  RealView-style defect exports (also as CSV), client presentations.
- **JPG** site photos with EXIF date, camera, author and GPS (one photo per project has no GPS).
  **PNG** renderings.
- **IFC4** per project (site, building, storeys, `IfcSpace` with names and areas, walls with
  `Pset_WallCommon.FireRating = EI 30`), with simple box geometry for walls, slabs and rooms, so
  the 3D view has something to show. Opens in IfcOpenShell and any IFC viewer.
- **DXF** floor plan per project (`09_Plaene/<nr>_Grundriss_EG_1-100.dxf`): room outlines, room
  names and areas, title block. Made with ezdxf.
- **.pln / .dwg** placeholders for name-only indexing.

Edge cases in `Projekte/_Diverses/`: NFD umlaut file name (as macOS writes it), password PDF
(password `demo`), corrupt PDF, empty file, duplicate file, `.DS_Store`, Office lock file `~$…`,
deep folder path. File dates (mtime) are set to the document date.

## Norms

- `Normen/TEST-Normen/` has three invented norms, `TEST 901` (2026, plus the replaced 2019 edition
  for change alerts), `TEST 902` and `TEST 903`. Each section is on its own page, so citations
  with document, page and edition can be tested.
- A small set of fake norms with scans for OCR, a withdrawn norm and a register CSV is committed in
  [backend/tests/fixtures/fake_norms](../backend/tests/fixtures/fake_norms/README.md). It is not part of this share.
- `norm-register.csv` lists real SIA and VKF norms as **register rows only** (number, edition,
  title, no text). Editions are marked `ungeprüft` and must be checked against the SIA register
  before the pilot.

## Load it onto a Synology NAS (DSM 7)

1. In **Control Panel > Shared Folder**, create a share, for example `Dossra-Demo`.
2. Copy the contents of `out/Dossra-Demo/` into it, for example from a Mac via Finder
   (`smb://<nas>/Dossra-Demo`) or with `rsync -rt out/Dossra-Demo/ <nas>:/volume1/Dossra-Demo/`.
   Or upload `Dossra-Demo.zip` in File Station and choose **Extract**.
3. In **Control Panel > Group**, create the groups from `seed.json`: `projekte`, `buero-leitung`,
   `bauleitung`, `administration`, `lernende`, `extern-partner`.
4. In File Station, set folder permissions as in `access_rules` in `seed.json`
   (right-click > Properties > Permission). The main ones: `_Office/Personal` only `buero-leitung`;
   `_Office/Finanzen` only `buero-leitung` and `administration`; `Projekte/2402_…` also `extern-partner`.
5. Create a NAS user for Dossra with **read-only** access. To test permissions, create a few test
   users from `seed.json` in different groups and compare what Dossra shows each of them.

## Privat mode demo (family NAS)

`python3 demo-data/generate_privat.py` builds `out/Dossra-Privat/` (about 80 files of the invented family Muster:
tax papers, QR bills, holiday photos from three years ago, old screenshots, an old laptop backup) and
`out/seed-privat.json`. Dates follow today's date. How to load it: [docs/privat.md](../docs/privat.md).
