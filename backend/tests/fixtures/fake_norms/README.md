# Fake norms

Invented norms for testing the register, search, OCR and change alerts. They contain **no text, titles or numbers of
real standards** and may be used and shared freely. Every page says "FIKTIVES TESTDOKUMENT". The topics are harmless
office subjects on purpose, so no value can be mistaken for a real building rule.

| File | Kind | Status | Tests |
| --- | --- | --- | --- |
| `TN_101_2021.pdf` | text, 4 pages | ersetzt | change alert, old edition (12 plans per roll) |
| `TN_101_2026.pdf` | text, 5 pages | gültig | replaces 2021 (8 plans per roll) |
| `TN_102_2024.pdf` | text, 4 pages | gültig | citation with page and edition |
| `TN_103_2023.pdf` | scan, 3 pages | gültig | OCR |
| `TN_104_2022.pdf` | scan with a stamp, 3 pages | gültig | OCR |
| `TN_105_2018.pdf` | scan, 3 pages | zurückgezogen | OCR, alert without a successor |
| (none) | TN 106:2027, register row only | Entwurf | entry without a document |

`register.csv` has one row per edition. The publisher is "Dossra Test (fiktiv)" and every title ends in "(Beispiel)".

## Regenerate

Edit the `NORMS` list in `generate.py`, then:

```bash
cd backend
uv run python tests/fixtures/fake_norms/generate.py
uv run pytest tests/test_fake_norms.py
```

Commit the changed PDFs and `register.csv` too. The scans need the DejaVu fonts (`apt install fonts-dejavu-core`).

## Load into a lab Dossra

1. Copy the PDFs into a folder named `Testnormen` at the top of the test share.
2. Wait until the source has been indexed, otherwise the entries have no text yet.
3. Import `register.csv` under Grundlagen with "CSV importieren", or run `dossra seed-norms register.csv`.
4. To see change alerts, link an active test project to TN 101:2021 and TN 105:2018, then import the CSV again.

Search for `Bohnenbehälter`: it must find TN 104:2022, page 3, which is only readable through OCR.

The larger demo office with projects and three more invented norms (`TEST 901` to `903`) is in
[demo-data](../../../../demo-data/README.md).
