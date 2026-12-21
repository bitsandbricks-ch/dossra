# Licence keys

Ported from Vigildex (ADR-0047: offline signed licences), cut down for one office per installation.

Code: `backend/src/dossra/core/licence.py` (format, signature check, states), `core/signing.py` (signature keys),
`modules/licence.py` (installing, the licence that applies, the indexing gate), `api/licence.py` (API),
`tools/licensing/dossra_licence.py` (issuing keys, not in the image). Tests: `backend/tests/test_licence.py`.

## What a key does

**Without a valid key, indexing pauses. Search keeps working.** People can still search, open files, and use
projects, norms and alerts with everything indexed so far. Nothing is ever locked away. What stops:

- the scheduled sync (`sources.sync_all`, `sources.sync`) and reading pending files (`index.process_pending`): the
  jobs finish with `{"skipped": "licence"}` and log a warning;
- the **Synchronisieren** button of a source: HTTP 402 with a German message.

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

## API

| Call | Who | Notes |
| --- | --- | --- |
| `GET /api/licence` | anyone signed in | state, `indexing`, `days_left`, `lab`, warnings; admins also get the licence, limits and usage |
| `PUT /api/admin/licence {"text": …}` | admin | 422 with a German message if the key is refused; installing the same key again changes nothing; audited as `licence.install` |

Command line: `dossra licence` shows the state, `dossra licence --install FILE` installs a key.

## Format

```
-----BEGIN DOSSRA LICENCE-----
<base64, 64 characters per line>
-----END DOSSRA LICENCE-----
```

Inside: `{"v": 1, "payload": "<base64 JSON>", "sig": {"alg", "kid", "mldsa87", "ed25519"}}`. The payload
(`dossra-licence/1`) holds `licence_id`, `issued_at`, `not_before`, `expires_at`, `grace_days`, `licensee`
(`name`, `reference`, `contact`), `limits` (`users`, `sources`) and `evaluation`. Unknown fields are refused, so an
old Dossra never ignores something a newer key says.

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
`--licence-id`. `DOSSRA_LICENCE_PASSPHRASE` can supply the passphrase for scripts.

Every issued key is appended to `<key>.issued.jsonl` next to the key file. Keep it with the key. Keep two encrypted
copies of the key file offline. If the key leaks, remove its entry from `licence_trust.json` in the next release and
issue new keys to every office.

For your own lab, either set `DOSSRA_ENV=lab`, or make a `--dev` key, which only a `development` install accepts.

## Adding a gate later

Gate the step that starts work, never reading: call `licence.indexing_allowed(s)` (or a new check next to it in
`modules/licence.py`) in the job or route, and answer 402 with a German message from a route. Add a test to
`tests/test_licence.py`.
