# ARDE demo data

A fake NAS share for testing Dossra, built around ARDE Architektur AG's public projects.

Project names, places, years, clients and construction types come from the public pages at
[arde.ch/projekte](https://www.arde.ch/projekte/) (read 2026-12-21). **Everything else is invented**:
documents, numbers, people, firms, photos and plans. Every file says `DEMODATEN` in its footer,
first line, metadata or image caption. No text or images are copied from arde.ch, and no SIA norm
text is included.

## Build it

```bash
pip install -r demo-data/requirements.txt
python3 demo-data/generate.py --zip
```

It takes about 30 seconds and is deterministic. The output goes to `demo-data/out/` (git-ignored):

| Path | What it is |
| --- | --- |
| `ARDE-Demo/` | The share. Copy it onto the NAS as is. |
| `ARDE-Demo.zip` | The same share, plus `_dossra/` with the three files below. |
| `seed.json` | Projects, users, project roles and access rules for `dossra seed demo-data/out/seed.json` |
| `norm-register.csv` | Register rows for `dossra seed-norms demo-data/out/norm-register.csv` (columns `code,edition,title,publisher,status,viewer_url,topics,keywords`) |
| `manifest.json` | One entry per file: path, project, kind, date, `needs_ocr`, `restricted_to_groups`, `expected_terms`, `edge_case` |

## What's in the share

About 400 files, 15 MB.

```
ARDE-Demo/
  Projekte/
    0901_Insel_Schwanau_zeitzone/        archived, 2009, canton client, heritage
    1402_Infopavillon_Boedmeren/         archived, timber pavilion with shingles
    1701_Schulhaus_Halti_Erweiterung/    archived, timber school extension
    1703_Bebauung_Sust_Brunnen/          archived, masonry MFH
    2003_MFH_Foehneneich_Brunnen/        done, 11 flats, fibre-concrete facade
    2205_MFH_Hansen_Oberaegeri/          done (ZG), Holz100 timber
    2402_Doppelkindergarten_Brunnen/     done, with partner PLAR (external group can see it)
    2404_Raiffeisenbank_Muotathal_Umbau/ done, site management only
    2406_EFH_Tgesa_Scalfin_Sedrun/       active (GR), design phase only
    2503_MFH_Schoental_Oberarth/         active, under construction, handover Jan 2027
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
  `Pset_WallCommon.FireRating = EI 30`). No geometry. Opens in IfcOpenShell.
- **.pln / .dwg** placeholders for name-only indexing.

Edge cases in `Projekte/_Diverses/`: NFD umlaut file name (as macOS writes it), password PDF
(password `demo`), corrupt PDF, empty file, duplicate file, `.DS_Store`, Office lock file `~$…`,
deep folder path. File dates (mtime) are set to the document date.

## Norms

- `Normen/TEST-Normen/` has three invented norms, `TEST 901` (2026, plus the replaced 2019 edition
  for change alerts), `TEST 902` and `TEST 903`. Each section is on its own page, so citations
  with document, page and edition can be tested.
- `norm-register.csv` lists real SIA and VKF norms as **register rows only** (number, edition,
  title, no text). Editions are marked `ungeprüft` and must be checked against the SIA register
  before the pilot.

## Load it onto a Synology NAS (DSM 7)

1. In **Control Panel > Shared Folder**, create a share, for example `ARDE-Demo`.
2. Copy the contents of `out/ARDE-Demo/` into it, for example from a Mac via Finder
   (`smb://<nas>/ARDE-Demo`) or with `rsync -rt out/ARDE-Demo/ <nas>:/volume1/ARDE-Demo/`.
   Or upload `ARDE-Demo.zip` in File Station and choose **Extract**.
3. In **Control Panel > Group**, create the groups from `seed.json`: `projekte`, `buero-leitung`,
   `bauleitung`, `administration`, `lernende`, `extern-plar`.
4. In File Station, set folder permissions as in `access_rules` in `seed.json`
   (right-click > Properties > Permission). The main ones: `_Office/Personal` only `buero-leitung`;
   `_Office/Finanzen` only `buero-leitung` and `administration`; `Projekte/2402_…` also `extern-plar`.
5. Create a NAS user for Dossra with **read-only** access. To test permissions, create a few test
   users from `seed.json` in different groups and compare what Dossra shows each of them.
