# Norm register

Dossra keeps a register of norms: number, edition, title, publisher, status, the date it applies from, the edition
that replaced it, topics, keywords, section numbers with the office's own notes, and a link to the publisher's viewer.

## Norm text

The register itself never holds norm text: section entries hold only the section number, a short title and the
office's own words, never copied or paraphrased passages.

An entry's full text is kept only when **Volltext im Index** is switched on for that entry (see
[grundlagen.md](grundlagen.md#full-text-in-the-index)). Mike decided on 2026-12-21 to index VKF fire rules from their
public PDFs and the office's own copies of paid standards (SIA etc.), keeping the source link on every entry so an
entry can go back to link-only if a publisher changes its terms or objects. Paid standards come only from the
office's own copy and stay in the office; an office setting turns them back to register-only.

## Change alerts

- When an edition is marked "ersetzt" or "zurückgezogen", every active project linked to it gets an alert
  (`norms.check_replacements`, daily, and at once when an admin registers a new edition).
- Watched laws and pages are checked weekly (`norms.check_watches`): Fedlex and EUR-Lex acts by their newest
  version, the VKF news feed by its newest item, other pages by their text. A new version or a changed page raises an
  alert. Free Grundlagen entries are watched automatically; sources, terms and rules are in
  [grundlagen.md](grundlagen.md#änderungen-automatisch-verfolgen). Off when `DOSSRA_OUTBOUND_ENABLED=false`.

## Import

`dossra seed-norms file.csv` or the admin screen. Columns: `code, edition, title, publisher, status, viewer_url,
topics, keywords` (lists separated by `;`), optionally `pack, full_text_url, file_path, deadline` (see
[grundlagen.md](grundlagen.md)). Status `ungeprüft` imports as "gültig" and not verified. Statuses: gültig, wird
ersetzt (a new edition is announced), ersetzt, zurückgezogen, Entwurf.

## Pages (web UI)

| Path | What it shows | Code |
| --- | --- | --- |
| `/grundlagen` | The register with laws, own rules and contracts, filtered by pack (see [grundlagen.md](grundlagen.md)). Admins: "Eintrag erfassen", "CSV importieren". `/normen` redirects here. | `web/src/pages/norms/GrundlagenPage.tsx` |
| `/normen/:id` | One entry: Planschild (number, edition, status, viewer link), the office's section notes, other editions, projects that work to it, open alerts, watched pages. Admins: edit, new edition, mark checked, delete. | `web/src/pages/norms/NormDetailPage.tsx` |
| `/meldungen` | Alert inbox. Open or all, filter by kind, "Erledigt" (project lead for project alerts, admin otherwise; the server decides). | `web/src/pages/alerts/AlertsPage.tsx` |
| `/meldungen/seiten` | Watched laws and pages with source (Fedlex, EUR-Lex, Newsfeed, Seite), current version, last check and change. Admins: add, pause, delete (not automatic ones: pause them), "Jetzt prüfen". | `web/src/pages/alerts/WatchesPage.tsx` |

The pages use the shared soft look in `web/src/styles.css`. `pages/norms/register.css` adds only a few extras (a quiet
button, warning tags, the Meldungen tabs), scoped under `.reg`.

Every norm page shows the register notice: register only, the norm itself is in the publisher's viewer, and Dossra
is a research aid, not a compliance check. The section form says "Keinen Normtext abschreiben" next to the fields.

API calls live next to the pages (`pages/norms/api.ts`, `pages/alerts/api.ts`). Besides the routes above, the pages
use `PATCH /api/watches/{id}` (rename, new URL, link to a norm, pause), `POST /api/watches/check` (queue
`norms.check_watches` now) and the `kind` and `norm_id` filters on `GET /api/alerts`.

## Tests

- Fake norms (PDFs, scans, register CSV) for tests and the lab: `backend/tests/fixtures/fake_norms/README.md`,
  checked by `backend/tests/test_fake_norms.py`.
- Grundlagen: see [grundlagen.md](grundlagen.md).
- Web: `cd web && npm test`. The pages run against a fake server (`pages/norms/testing.tsx`).
- API: `backend/tests/test_norms_api.py` runs against a real, throwaway Postgres database and is skipped without one:
  `DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost:5432/dossra_test uv run pytest`.
  It empties all tables before each test, so the database name must end in `_test` (CI, with its throwaway Postgres, is the exception).
