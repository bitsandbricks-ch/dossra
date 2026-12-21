# ADR-0001 Modules as signed private packages, loaded per licence; content packs gated the same way

Status: accepted · 2026-12-21 (Mike approved the approach) · issue #104 · related: [licensing.md](../licensing.md)
(licence keys, PR 58), [adding-a-connector.md](../adding-a-connector.md) (entry points), Vigildex ADR-0032 (SDK
versioning), ADR-0035 and ADR-0064 (signed provider catalog, wheel digests), ADR-0056 (module framework), ADR-0077
(licence tiers and feeds), mock "Idee 20: Dossra Basis plus Module" (System › Module und Lizenz)

This is a design note. Nothing in it is built yet.

## Context

The mock Idee 20 splits Dossra into **Dossra Basis** (always on: file search, OCR, viewer, versions, notes,
duplicates, data sources, permissions, Schweiz base data) and **modules** for different kinds of office
(Architektur, Ingenieur, Tech, Treuhand, Immobilien, Privat). A module can carry **content add-ons** (Normenregister-Abo,
more cantons, Grundstücke Plus). One licence key says which modules and add-ons an office has. An office can run
several modules at once.

Today all code lives in one public repository (`bitsandbricks-ch/dossra`) and ships in one image. The licence key
(PR 58) only pauses indexing; it has no notion of modules. Connectors already load as external packages through the
`dossra.providers` entry point group and `DOSSRA_PROVIDER_PACKAGES`, the same way Vigildex loads providers.

Mike's question: should the key decide what is only *unlocked*, or also what is *installed* and *shipped*?

Rules that hold whatever we pick:

- **Search keeps working and nothing is locked away.** Data an office built up stays readable after a licence or
  module ends. Only new work stops (new imports, new data packs, edits in a module's pages).
- Self-hosted first. Client files and the index stay in the office.
- Mike must be able to maintain it alone: conventional code, no clever abstractions, tests, docs.
- SIA norms stay register-only in every package and pack.

## Options

### (a) All code in one image, gated at run time by the key

| | |
| --- | --- |
| What ships | Every module, to every office. One image on GHCR. |
| What a customer can see | All module code inside the image (and in the public repository). Unlicensed modules are hidden in the UI and refuse to start work. |
| Upgrade path | Install a new key; the module turns on at once, no restart. Updates come with the image. |
| Risk of bypass | High. The check is one Python function in an image anyone with Docker can open, and the repository is public. Removing it takes minutes. |
| Effort | Low: about 2 to 3 days (module manifest and gate like Vigildex ADR-0056, a `modules` claim in the key, nav filter, System page tab, tests). |

### (b) Optional module packages, installed per office, loaded only when licensed (chosen)

| | |
| --- | --- |
| What ships | The base image ships Dossra Basis only. Each licensed module arrives as a signed package and is installed into `DOSSRA_DATA_DIR/modules`. |
| What a customer can see | Only the code of modules they licensed. Unlicensed modules appear as cards in System › Module und Lizenz (name, what's included, "30 Tage testen"), with no code on disk. |
| Upgrade path | New key → the server fetches the newly licensed module (or the admin uploads it) → verifies → restarts itself. Module updates arrive the same way, without a new image. |
| Risk of bypass | Medium. A licensed office still has the code on disk and could patch the check, or pass the package on. But an office without the module never gets its code, and the packs and updates (the real ongoing value) need a valid key. |
| Effort | High: about 2 to 3 weeks before the first module runs this way (see "What we must build"). |

### (c) Separate images per module

| | |
| --- | --- |
| What ships | One image per module, or per combination of modules. |
| What a customer can see | Everything inside the images they pull. |
| Upgrade path | Change the image tag in Compose and redeploy. Running two modules means either a combined image for every combination or one extra container per module. |
| Risk of bypass | Same as (a) for any image the office can pull; private images need per-office registry credentials. |
| Effort | Highest. Six modules give 63 combinations, or one container per module, which breaks the two-container setup (server + db). Shared Python state (jobs, scheduler, search index) would have to cross container boundaries. |

### Comparison

| | (a) one image | (b) packages | (c) images |
| --- | --- | --- | --- |
| Unlicensed code at the office | yes | no | depends on image |
| Turn on a module | new key | new key + fetch + restart | new image + redeploy |
| Several modules at once | yes | yes | hard |
| Two containers stay two | yes | yes | no |
| Bypass | trivial | needs a licensed copy | needs the image |
| Fits Vigildex patterns | ADR-0056 | ADR-0032/0035/0064 + updater | no precedent |
| Effort | days | weeks | most |

## Decision

**(b).** The base image ships Dossra Basis only. Each module is its own package in a private repository, delivered as
a signed artefact and loaded only when the licence lists it. Content packs are separate signed data bundles, gated by
the licence the same way.

Why: it is the only option where the licence decides what is shipped, it keeps the two-container setup and several
modules per office, and it reuses patterns that already exist (connector entry points, Vigildex provider catalog and
updater, offline signed licences).

Honest limit: self-hosted code can always be patched. The package split protects modules from offices that never
licensed them; the content packs and updates are what a key really protects.

### 1. Module packages

- A module is a Python package (`dossra-architektur`, …) with a backend part, a web bundle and a manifest. It
  exposes the entry point group `dossra.modules`, just as connectors use `dossra.providers`.
- The **module SDK** lives in the public core (`backend/src/dossra/modules/sdk/`), with its own version like
  Vigildex ADR-0032. A module's manifest names the SDK range it was built for; the core refuses a module outside it
  and keeps running.
- `ModuleManifest` declares, as plain data: `id`, `name`, `version`, `sdk`, `routers`, `job_handlers`,
  `schedules` (added to the Aufgaben page like `SYSTEM_SCHEDULES`), `nav` (sidebar items), `search_fields`, the
  migrations folder, and the web bundle path. The core wires these in at start. No other hook.
- **Database:** each module has its own Alembic branch (`version_locations`) and table prefix (`arch_…`). Tables
  are never dropped when a module ends.
- **Search fields:** the Tantivy schema is fixed when the index is created. A module that adds fields triggers
  `index.rebuild` (from Postgres, no NAS read) once after install.
- **Web:** the React app loads each module's bundle with a dynamic `import()` from `/modules/<id>/web/index.js`.
  React and `@bitsandbricks/ui` are shared through an import map, so bundles do not carry their own copies. The bundle
  exports its routes and sidebar items.
- **Source:** one private repository, `bitsandbricks-ch/dossra-modules`, with one folder per module. One repo
  instead of six keeps releases, CI and Mike's maintenance simple. Split later only if a module gets its own team.

### 2. Delivery and verification

- Each release is a wheel, built in CI with its SHA-384 written into a **signed module catalog**
  (`dossra-module-catalog/1`, hybrid ML-DSA-87 + Ed25519, the same scheme as the licence; ported from Vigildex
  ADR-0035 and ADR-0064). The catalog signing key is offline, like the licence key. The trust store ships in the
  core.
- **Two ways in**, so air-gapped offices work too:
  1. **Upload/inbox:** the admin uploads the module file in System › Module und Lizenz, or copies it into
     `DOSSRA_DATA_DIR/modules/inbox/`.
  2. **Download:** the server fetches licensed modules from the private registry. The licence carries a download
     token for that.
- The server installs a module only if: the catalog verifies, the wheel's SHA-384 matches, the module's SDK range
  fits, and the licence lists the module (or did before, see section 4). Then it builds a new **generation**
  (`modules/gen-N`, previous kept, like the Vigildex updater), restarts itself (the process exits; Compose
  `restart: unless-stopped` brings it back), and checks the installed files against the catalog's content digest
  before importing anything. One failure refuses the generation and the old one keeps running.
- A module never imports core internals outside the SDK, and never replaces a core module (the generation is
  appended to the import path).

### 3. Licence format

A new payload `dossra-licence/2` adds:

```json
"modules": {"architektur": {"until": "2027-12-31", "trial": false}},
"content": {"normen": {"until": "2027-12-31"}, "kantone": {"until": "2027-12-31", "scope": ["SZ", "ZG", "LU", "ZH"]}},
"download": {"token": "<opaque, per office>"}
```

Basis needs no entry. Version 1 keys stay valid and mean Basis only. Older Dossra releases refuse version 2 keys
(unknown fields are refused), so a key never silently means less than it says.

### 4. What the licence does to a module, by state

| Module state | Code | Pages | New work (imports, edits, module jobs that fetch data) | Search |
| --- | --- | --- | --- | --- |
| Never licensed | not on disk | card only, "30 Tage testen" | — | Basis search as usual |
| Trial / licensed / grace | installed, loaded | full | on | module fields included |
| Ended (after grace) | stays installed, loaded | **read-only** | off: routes answer 402 with a German message, jobs end with `{"skipped": "licence"}` | **keeps working**, module fields included |
| Removed by the admin | removed from the generation | gone | off | Basis search; module tables kept, back when reinstalled |

So an ended module is still loaded: that is what keeps its data readable. Module updates stop when the licence
ends. Basis keeps today's rule (indexing pauses, search works).

Admins can also switch a licensed module off per installation, as in Vigildex ADR-0056. Switch and licence are
separate: the switch never grants what the licence lacks, and the licence never switches anything off.

Trials: a trial is a key Mike issues with `"trial": true` (the "30 Tage testen" button asks for one). No
self-started trial on the server, because a database reset would restart it.

### 5. Content packs

- Separate signed data bundles (`dossra-pack/1`, the same signature scheme): norm register, canton data, tax
  limits. Each has an id, a sequence date and a scope. They update on their own schedule, without a new release.
- A pack installs only if the licence's `content` entry for it is valid (grace included) on the pack's sequence
  date, as Vigildex ADR-0077 does for feeds.
- Installed pack data is never removed. After the entitlement ends, new packs are refused and the data shows its
  date ("Stand 03.2027").
- The SIA rule holds in packs: register entries only (number, edition, notes, viewer link), never norm text.

## Consequences

- **The public repo:** module code must move out of `bitsandbricks-ch/dossra` into the private repo. What already
  sits in the public git history stays public; only new module work is protected.
- **Projekte stays in Basis** (Mike, 2026-12-21). Every module builds on the project pages and adds its own fields
  and pages; no module depends on another. Norms, IFC/DXF plans and 3D, and `standort` (Grundstücke) are the first
  candidates for Architektur.
- The pilot office gets a version 2 key with Architektur, so it sees no change.
- Development: a developer install loads modules from a local checkout (`DOSSRA_ENV=development` and an editable
  install), without catalog or download. Tests for the gate run in the core with a small fake module.
- More moving parts for Mike: a second repo, a catalog key, a release workflow and a registry. Each is a port of a
  Vigildex piece he already runs.

## What we must build (later, one issue each)

1. Module SDK and manifest in the core, `dossra.modules` entry point loading, gate and read-only mode, fake test
   module.
2. Licence format 2 (`modules`, `content`, `download`) and the issuing tool options.
3. Module catalog (format, signing, `dossra module-catalog build|verify`), generations, inbox and upload.
4. Web: import map and dynamic module bundles.
5. System › Module und Lizenz page (Idee 20).
6. Private `dossra-modules` repo with the release workflow; move the Architektur code.
7. Content packs (format, install, licence check), starting with the norm register.
8. Download from the private registry (open: where it runs; see below).

## Open questions

- **Registry:** GHCR private packages need a GitHub token per office. Options: a small download service that checks
  the licence's download token and hands out short-lived links, or upload/inbox only for the first offices.
  Recommendation: upload/inbox first; decide the registry when there is a second office.
- **Module split:** the exact line between Basis and Architektur for norms (the register is "Grundpaket Schweiz" in
  Basis, the subscription is an add-on) is decided when the code moves. Projekte is settled: Basis.

## Alternatives not taken

- **(a)** is the cheapest and would be enough for one pilot office, but ships every module's code to every office
  and makes the key a switch anyone can remove.
- **(c)** breaks the two-container setup and cannot run several modules at once without one image per combination.
