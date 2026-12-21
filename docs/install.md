# Install on a Synology NAS

Dossra runs as two containers in Synology **Container Manager** (DSM 7.2 or later, x86-64 models):

| Container | Image | Holds |
| --- | --- | --- |
| `dossra` | `ghcr.io/bitsandbricks-ch/dossra` | API, web UI, job workers, scheduler, search index, OCR tools |
| `db` | `postgres:16` | users, sources, documents and page text, norm register, jobs |

Nothing from the NAS is mounted into the containers. Dossra reads the shares over SMB with its own client and a
read-only account, so the NAS folder permissions still apply.

## 1. Prepare the NAS

1. **Package Center**: install Container Manager.
2. **Control Panel > File Services > SMB**: SMB must be on (it already is when the Macs use the NAS).
3. **Control Panel > User & Group**: create a user `dossra-leser` with **read-only** access to the shared folders
   Dossra should search, and no access to the rest. Do not use an admin account.
4. **File Station**: create the folder `docker/dossra` (on `/volume1`).

## 2. Put the two files on the NAS

From this repository, copy into `docker/dossra`:

- `docker-compose.yml`
- `.env.example`, renamed to `.env`, with the values filled in:

| Setting | What to put |
| --- | --- |
| `POSTGRES_PASSWORD` | a long random string. Do not change it after the first start. |
| `DOSSRA_ADMIN_EMAIL`, `DOSSRA_ADMIN_PASSWORD` | the first admin. Change the password after the first sign-in. |
| `DOSSRA_SECRET_KEY` | output of `openssl rand -base64 32`. It seals the NAS passwords; keep a copy in the password manager. |
| `DOSSRA_OFFICE_NAME` | the office name for the header |
| `DOSSRA_PORT` | the port on the NAS, default `8000` |

Tip: on a Mac, Finder hides files starting with a dot. Upload the file as `env.txt` with File Station and rename it to
`.env` there.

## 3. Create the project

1. **Container Manager > Project > Create**.
2. Name `dossra`, path `/volume1/docker/dossra`, source "Use existing docker-compose.yml".
3. Skip the Web Station step and finish. Container Manager pulls both images and starts them.
4. Wait about a minute, then open `http://<nas-address>:8000`. The first start creates the tables, the first admin
   and the norm register (`dossra bootstrap`, run on every start and safe to repeat).

Check `http://<nas-address>:8000/api/health`: it answers `{"ok": true, ...}` when the server runs.

## 4. Add the NAS as a source

Sign in as admin, open **Admin > Quellen**, add an SMB source with the NAS's LAN address (not `localhost`, which is
the container itself), the share name, and the `dossra-leser` account. Set the folder rules and NAS groups, then
start a sync. Command-line alternative (SSH on the NAS):

```sh
cd /volume1/docker/dossra
sudo docker compose exec dossra dossra add-source NAS --provider smb.share \
  --settings '{"server": "192.168.1.10", "share": "Projekte", "username": "dossra-leser"}' --groups projekte
```

It asks for the password of `dossra-leser` and starts the first sync.

## HTTPS (optional)

**Control Panel > Login Portal > Advanced > Reverse Proxy**: forward `https://dossra.<office-domain>` to
`http://localhost:8000`, then set `DOSSRA_SECURE_COOKIES=true` in `.env` and restart the project.

## Update

Every push to `main` publishes a new image (`latest` and `sha-<commit>`). To update:

- **Container Manager > Project > dossra > Action > Stop**, then **Image**: update `ghcr.io/bitsandbricks-ch/dossra`,
  then **Project > Action > Start**, or
- over SSH: `cd /volume1/docker/dossra && sudo docker compose pull && sudo docker compose up -d`.

To pin a version, set `DOSSRA_VERSION=sha-1a2b3c4` in `.env`.

If the pull is refused, the image is still private on GitHub: in the organisation's **Packages > dossra > Package
settings**, set the visibility to public (the code is public anyway), or add `ghcr.io` with a token that has
`read:packages` under **Container Manager > Registry > Settings**.

## Backup

What matters is the database and the secret key. The search index and OCR text cache in the `dossra-data` volume can
be rebuilt from the database (job `index.rebuild`, `POST /api/admin/index/rebuild`), and the office files stay on the NAS.

```sh
cd /volume1/docker/dossra
sudo docker compose exec -T db pg_dump -U dossra dossra | gzip > backup/dossra-$(date +%F).sql.gz
```

Back up `/volume1/docker/dossra` (with `.env` and `backup/`) with Hyper Backup. If `DOSSRA_SECRET_KEY` is empty,
the key is in the data volume instead (`/var/lib/dossra/secret.key`); copy it out once with
`sudo docker compose cp dossra:/var/lib/dossra/secret.key backup/`.

Restore: start only `db` (`docker compose up -d db`), load the dump with
`gunzip -c backup/dossra-<date>.sql.gz | sudo docker compose exec -T db psql -U dossra dossra`, then start everything.

## Build the image yourself

```sh
docker build -t ghcr.io/bitsandbricks-ch/dossra:latest .
cp .env.example .env   # fill in POSTGRES_PASSWORD and the admin
docker compose up -d
```

The Dockerfile builds the web UI from `web/` (Node 22) and installs the backend with uv on `python:3.13-slim`, with
Tesseract (deu, fra, ita, eng), Ghostscript and OCRmyPDF. The image runs as user `dossra` (uid 1000) and keeps its
state in `/var/lib/dossra`.

## Behind Traefik

On a Docker host with an existing Traefik (network `frontend`, as for Hubra), add the overlay in `.env`:

```sh
COMPOSE_FILE=docker-compose.yml:docker-compose.traefik.yml
DOSSRA_HOST=dossra.local.reyki.net
```

No port is published then; Traefik serves `https://$DOSSRA_HOST` and secure cookies are on. Entry point and cert
resolver default to `websecure` and `letencrypt` (Hubra's names) and can be changed with
`DOSSRA_TRAEFIK_ENTRYPOINT` and `DOSSRA_TRAEFIK_CERTRESOLVER`.

## Automatic deploy

`.github/workflows/deploy.yml` deploys every new image from `main` to a Docker host on the home network. GitHub's
runners cannot reach that network, so the job runs on a **self-hosted runner** on the automation host, and drives
the Docker host over SSH (`DOCKER_HOST=ssh://...`). Nothing is copied to the Docker host: Compose reads
`docker-compose.yml`, the overlay and `.env` on the runner, and the Docker host pulls the image.

Order: `CI` and `Image` run on the push to `main`; when `Image` succeeds, `Deploy` pins `sha-<commit>`, runs
`docker compose pull` and `up -d`, and waits until the container reports healthy. Run it by hand under
**Actions > Deploy > Run workflow** (for example to roll back to an older `sha-...` tag).

Setup, once:

1. On the automation host, add a runner: **Repository > Settings > Actions > Runners > New self-hosted runner**,
   with an extra label such as `automation`. It needs the Docker CLI with the compose plugin, `ssh` and `curl`.
2. On the Docker host, a user that may run Docker (member of `docker`), with the runner's public key in
   `authorized_keys`.
3. **Settings > Environments**: create `production`. **Settings > Secrets and variables > Actions**:

| Name | Kind | Example |
| --- | --- | --- |
| `DEPLOY_ENABLED` | variable | `true` (anything else switches deploys off) |
| `DEPLOY_RUNNER_LABEL` | variable | `automation` |
| `DEPLOY_DOCKER_HOST` | variable | `ssh://deploy@docker.local.reyki.net` (empty: the runner's own Docker) |
| `DEPLOY_URL` | variable | `https://dossra.local.reyki.net` (checked after the deploy) |
| `DEPLOY_SSH_KEY` | secret | the private key from step 2 |
| `DEPLOY_KNOWN_HOSTS` | secret | output of `ssh-keyscan docker.local.reyki.net` |
| `DOSSRA_ENV` | secret | the whole production `.env` (see `.env.example`), with `COMPOSE_FILE` and `DOSSRA_HOST` for Traefik |

Keep `DOSSRA_SECRET_KEY` in `DOSSRA_ENV` and in the password manager: it seals the NAS passwords.

## CI

`.github/workflows/ci.yml` runs on every push and pull request:

- **backend**: `ruff check` and `pytest` against a Postgres 16 service, with the OCR tools installed.
- **web**: `npm ci` and `npm run build` in `web/` (skipped while there is no `web/package.json`).
- **docker**: builds the image, starts both containers with `docker compose`, checks health, sign-in and the OCR
  tools, restarts the server to prove `bootstrap` is idempotent, then removes everything.

`.github/workflows/image.yml` publishes the image to `ghcr.io` when `main` changes, and
`.github/workflows/deploy.yml` then deploys it (see "Automatic deploy").
