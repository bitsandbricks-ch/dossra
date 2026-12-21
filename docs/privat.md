# Privat mode (Dossra at home)

`DOSSRA_MODE=privat` turns Dossra into a search for a family NAS. The office features (projects, norms, alerts)
leave the rail; a Start page takes their place. Built from the mock board "Idee 18: Privat-Modus" (issue #108).

Everything on the Start page is read from what Dossra already indexed. Nothing is paid, sent or deleted, and every
list respects the NAS groups, the same as search: a file someone may not see is never counted, listed or zipped.

## Settings

| Variable | What it does |
| --- | --- |
| `DOSSRA_MODE` | `privat` (default `buero`) |
| `DOSSRA_OFFICE_NAME` | the header label, e.g. `Zuhause · Familien-NAS` |
| `DOSSRA_HOME_CANTON` | canton for the tax links and filing date, e.g. `SZ` |
| `DOSSRA_HOME_ADDRESS` | address for "Mein Zuhause", e.g. `Musterweg 1, 6440 Brunnen` |

## Rail and routes

Start `/`, Suche `/suche`, Dateien `/dateien`, Fotos `/fotos`, Steuern `/steuern`, Fristen `/fristen`, Grundlagen
`/grundlagen`, System `/admin`. Dateien, Fotos and Grundlagen are placeholders until their own pages exist
(folder browser #86, photo gallery #89). Sections: `web/src/shell/nav.tsx`; routes: `web/src/pages/home/routes.tsx`.
In office mode the `/api/home/*` calls answer 404.

## The cards

| Card | Where the data comes from | Code |
| --- | --- | --- |
| Steuerordner | One Dossra search per line (`tax_item` table) plus `AND <tax year>`. Status: `gefunden` when at least `expected` files match, `1 von 2` when fewer, `fehlt noch` when none. Säule 3a and Spenden add up the CHF amounts. The tax year is the running year from October, else the year before. "Alles als ZIP" zips the found files, one folder per line, and writes an audit entry. | `modules/home.py` `tax_folder`, `tax_zip` |
| Rechnungen | Files with a Swiss QR payment part ("Zahlteil" + "Empfangsschein"). Creditor and amount from the payment part, due date from "Zahlbar bis …" in the text. "bezahlt" is set by hand (`bill_payment`). | `parse_qr_bill`, `bills` |
| Fristen | Entered by hand on the Fristen page (`deadline`). The card shows the next date of each kind: ID, contract, insurance, warranty. | `deadlines`, `next_per_kind` |
| Fotos | Photos whose EXIF date ("Aufgenommen: …" in the extracted text) is within 3 days of today, 3 years back first, then other years. The label is the folder most of them are in. | `on_this_day` |
| Aufräumen | Duplicates (same SHA-256, as System › Doppelte Dateien), screenshots older than a year, backup folders not touched for a year. | `cleanup` |
| Mein Zuhause | geo.admin.ch, same rules as the address lookup: only the address leaves the house; off with `DOSSRA_OUTBOUND_ENABLED=false`. Kept a day per address. | `modules/zuhause.py` |

The tax card is a reference: it links the DBG (Art. 33, deductions) and the cantonal Wegleitung and says
"Nachschlagen, keine Steuerberatung". It never computes a tax.

## Changing things

- **A tax line**: on the Steuern page change the search or the expected count. New default lines: `DEFAULT_TAX_ITEMS`
  in `modules/home.py` (used only when the table is empty).
- **Säule 3a maximum**: add the year to `PILLAR_3A_MAX` when the Federal Council sets it (every two years).
- **A canton**: add a line to `CANTONS` with the Wegleitung page and the usual filing date.
- **A fact in "Mein Zuhause"**: add a `Layer` in `modules/zuhause.py` with the geo.admin.ch layer id and a function
  that turns the identify answer into a short text. The layer attributes were not checked against the live service
  when this was built (the build sandbox cannot reach geo.admin.ch); check them on the first install.

## Demo

```bash
python3 demo-data/generate_privat.py          # demo-data/out/Dossra-Privat/ and seed-privat.json
dossra add-source Familien-NAS --provider local.folder --settings '{"root_path": "…/Dossra-Privat"}' --groups familie
# after the first sync:
dossra seed demo-data/out/seed-privat.json --source Familien-NAS
```

The seed adds two family members (group `familie`, set their passwords under System › Benutzer), four deadlines,
the Steuerordner details and one paid bill.
