# Licence keys

Ported from Vigildex (ADR-0047: offline signed licences), cut down for one office per installation.

Code: `backend/src/dossra/core/licence.py` (format, signature check, states), `core/signing.py` (signature keys),
`core/module_registry.py` (Dossra Basis, the six modules and their state), `modules/licence.py` (installing, the
licence that applies, the indexing and module gates), `api/licence.py` (API),
`tools/licensing/dossra_licence.py` (issuing keys, not in the image). Tests: `backend/tests/test_licence.py`.

## What a key does

**Without a valid key, indexing pauses. Search keeps working.** People can still search, open files, and use
projects, norms and alerts with everything indexed so far. Nothing is ever locked away. What stops:

- the scheduled sync (`sources.sync_all`, `sources.sync`) and reading pending files (`index.process_pending`): the
  jobs finish with `{"skipped": "licence"}` and log a warning;
- the **Synchronisieren** button of a source: HTTP 402 with a German message.

The page is **System › Module und Lizenz** (`/admin/lizenz`, board "Idee 20"): Dossra Basis, the six modules with
their add-ons and state, how it works, and the key (Schlüssel eintragen).

Rebuilding the index from the database (`index.rebuild`) and norm reindexing still work, because they read nothing
new from the NAS.

A key can also carry soft limits on people and sources. Going over them shows a warning to admins; it never blocks.

## States

`DOSSRA_ENV` decides what "no key" means: `production` (the default) needs a key, `lab` is a test install that runs
everything with a "Testinstallation" banner, `development` is for tests and a developer's machine.

| State | Indexing | Shown |
| --- | --- | --- |
| `missing` | paused | production without a key: warning on every page |
| `lab` | on | `DOSSRA_ENV=lab` without a key: "Testinstallation" banner (kept even with a key) |
| `development` | on | `DOSSRA_ENV=development` without a key |
| `valid` | on | nothing |
| `expiring` | on | warning from 30 days before the end |
| `grace` | on | after the end, for `grace_days` (default 30): urgent warning |
| `expired` | paused | after the grace period |
| `not_yet_valid` | paused | before `not_before` |
| `invalid` | paused | a stored key no longer verifies (trusted keys changed, database row edited) |

If several keys are installed, the most recently issued one whose time window (start to end of grace) contains
today applies. Installing a renewal before the old key ends is the normal way to renew.

## Modules (licence version 2)

Design: ADR-0001 in `docs/adr/` (PR #105: modules as signed packages gated by the licence). Built so far: the licence format, the six
module manifests in the core, each module's state, the gate, and the System page. Not built yet: module packages,
the signed module catalog, web module bundles and content pack downloads (ADR steps 3, 4, 6, 7, 8).

**Dossra Basis** is always on (file search, OCR, viewer, Projekte, versions, notes, duplicates, sources, rights,
Schweiz base data). Projekte stays in Basis; modules add their own fields and pages to it. The six modules
(Architektur, Ingenieur, Tech, Treuhand, Immobilien, Privat) are declared as plain data in `core/module_registry.py`
(`MODULES`): id, name, tagline, what's included, and the add-ons (content packs) each card shows.

| Module state | Chip | New work in the module | Reading and search | Button |
| --- | --- | --- | --- | --- |
| `active` | Aktiv | on | on | Einstellungen |
| `trial` | Test, noch N Tage | on | on | Einstellungen, Lizenz eingeben |
| `grace` | Abgelaufen, noch N Tage nutzbar | on | on | Einstellungen, Lizenz eingeben |
| `expired` | Abgelaufen, nur lesen | **off** | **on** | Einstellungen (locked), Lizenz eingeben |
| `not_licensed` | Nicht lizenziert | off | Basis search as usual | 30 Tage testen (explains how to get a trial key) |

- A module is licensed until its `until` day (Swiss time), or to the end of the licence. After that it gets the
  licence's `grace_days`; a trial gets none. When the whole licence ends, its modules end with it.
- A version 1 key means Basis only: every module is "Nicht lizenziert".
- `DOSSRA_ENV=lab` or `development` without a key runs every module (`active`) with all add-ons and cantons, like
  indexing.
- **An ended module stays readable and search keeps working.** Gate only the step that starts new work:
  `licence.module_allowed(s, "architektur")` in a job, or `require_module(s, "architektur")` (402 with a German
  message) in a route. Never gate reading.
- Add-ons show as ticked when the licence's `content` has them (until their `until` plus grace). Content packs are not
  downloaded yet.
- **Einstellungen** opens the module's page `/admin/lizenz/<id>` (see below).
- To add a module: add a `ModuleManifest` to `MODULES` (and its add-ons), then a test in `tests/test_licence.py`.
  The id is what the licence's `modules` uses; an id this version does not know is accepted in a key and ignored.

## Settings page of a module

`/admin/lizenz/<id>` (`ModuleSettingsPage.tsx`, `api/module_settings.py`) has a switch for what the module uses. It
stores nothing itself; each switch exists elsewhere and applies to the whole office:

| Card | Switches | Saved with |
| --- | --- | --- |
| Funktionen | content and areas the module uses (`switches` in its manifest) | `PUT /api/admin/features` ([features.md](features.md)) |
| Kantone | all 26 cantons | `PUT /api/admin/daten/<kt>` ([data-modules.md](data-modules.md)) |
| Daten vom Bund | the parts of the module "Schweiz" | `PUT /api/admin/daten/ch.<part>` |

The last two show for modules with `parcels=True` (Architektur, Ingenieur, Immobilien).

**The licence decides first.** A canton is queried only when the licence covers it (scope of `kantone` or
`kantone_weitere`, grace days included; a pack without a scope covers all) **and** its switch is on. `geodata.is_enabled`
checks both, so a switch can only narrow the licence. Switching on an unlicensed canton answers 402. Off or unlicensed
stops new lookups in that canton (parcel search, ÖREB); stored parcels stay readable.

## API

| Call | Who | Notes |
| --- | --- | --- |
| `GET /api/licence` | anyone signed in | state, `indexing`, `days_left`, `lab`, warnings; admins also get the licence, limits and usage |
| `GET /api/modules` | anyone signed in | Basis and each module: state, German `label`, `writable`, `until`, `days_left`, add-ons |
| `GET /api/admin/modules/<id>` | admin | the module's settings page: state, switches, cantons, federal data parts |
| `PUT /api/admin/licence {"text": …}` | admin | 422 with a German message if the key is refused; installing the same key again changes nothing; audited as `licence.install` |

Command line: `dossra licence` shows the state and each module's state, `dossra licence --install FILE` installs a
key.

## Format

```
-----BEGIN DOSSRA LICENCE-----
<base64, 64 characters per line>
-----END DOSSRA LICENCE-----
```

Inside: `{"v": 1, "payload": "<base64 JSON>", "sig": {"alg", "kid", "mldsa87", "ed25519"}}`. The payload holds
`format`, `licence_id`, `issued_at`, `not_before`, `expires_at`, `grace_days`, `licensee` (`name`, `reference`,
`contact`), `limits` (`users`, `sources`) and `evaluation`. Unknown fields are refused, so an old Dossra never
ignores something a newer key says.

`format` is `dossra-licence/2` for new keys, which may also carry:

```json
"modules": {"architektur": {}, "ingenieur": {"until": "2027-01-10", "trial": true}},
"content": {"kantone": {"scope": ["SZ", "ZG", "LU", "ZH"]}, "normen": {"until": "2027-12-31"}},
"download": {"token": "<opaque, per office, for fetching module packages later>"}
```

`until` is the last day (Swiss time) and may not be after the licence ends; without it, the claim runs to the
licence end. Ids are lower case (`[a-z][a-z0-9_]`). Keys in `dossra-licence/1` (everything issued before) still work
and mean Dossra Basis only; they cannot carry `modules`, `content` or `download`. Dossra releases before this one
refuse version 2 keys. The download token is never shown in the API.

The signature has two halves, ML-DSA-87 and Ed25519, and both must verify (same scheme as Vigildex). The signed
bytes are the payload exactly as sent. The server holds only public keys, in
`backend/src/dossra/data/licence_trust.json`. Keys marked `"dev": true` are accepted only with
`DOSSRA_ENV=development`. Dossra never calls home: the check is offline.

The stored key text is checked again every time it is used, so editing the `licence` table does not extend a licence.

## Issuing keys (Mike)

Do this on your own machine, ideally offline, with a checkout of the repository. The private key never goes into the
repository, the image or a chat.

```sh
cd backend
# Once: create the issuing key. Asks for a passphrase of 16+ characters.
uv run python ../tools/licensing/dossra_licence.py keygen --out ~/secure/dossra-licence-2027.key --comment "prod 2027"
# Paste the printed entry into "keys" in src/dossra/data/licence_trust.json, commit, release.

# Per office:
uv run python ../tools/licensing/dossra_licence.py issue --key ~/secure/dossra-licence-2027.key \
  --licensee "Muster Architektur AG" --reference K-1001 --days 365 --users 15 --out muster-2027.licence
uv run python ../tools/licensing/dossra_licence.py inspect muster-2027.licence
```

Options of `issue`: `--days` (default 365), `--start` (ISO date, default now), `--grace-days` (default 30),
`--users`, `--sources` (soft limits, default unlimited), `--evaluation` (trial key, shows a warning),
`--licence-id`, and for modules (repeat each as needed):

- `--module architektur` or `--module architektur@2027-06-30`: a licensed module;
- `--trial ingenieur` (30 days from the start, `--trial-days` changes that) or `--trial ingenieur@2027-01-10`;
- `--content normen`, `--content kantone:SZ,ZG,LU,ZH`, `--content kantone@2027-06-30:SZ`: content packs;
- `--download-token TOKEN`.

A trial for one module ("30 Tage testen" on the System page) is a new key: the office's current modules plus
`--trial <module>`, with the same `--days` end as their licence. Installing it replaces the old key at once. `DOSSRA_LICENCE_PASSPHRASE` can supply the passphrase for scripts.

Every issued key is appended to `<key>.issued.jsonl` next to the key file. Keep it with the key. Keep two encrypted
copies of the key file offline. If the key leaks, remove its entry from `licence_trust.json` in the next release and
issue new keys to every office.

For your own lab, either set `DOSSRA_ENV=lab`, or make a `--dev` key, which only a `development` install accepts.

## Adding a gate later

Gate the step that starts work, never reading: call `licence.indexing_allowed(s)` (or a new check next to it in
`modules/licence.py`) in the job or route, and answer 402 with a German message from a route. Add a test to
`tests/test_licence.py`.
