# Install on a Synology NAS

Dossra runs as two containers in Synology **Container Manager** (DSM 7.2 or later, x86-64 models):

| Container | Image | Holds |
| --- | --- | --- |
| `dossra` | `ghcr.io/bitsandbricks-ch/dossra` | API, web UI, job workers, scheduler, search index, OCR tools |
| `db` | `postgres:19` | users, sources, documents and page text, norm register, jobs |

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
| `DOSSRA_MODE` | `buero` (default) or `privat` for a family NAS at home ([privat.md](privat.md)) |
| `DOSSRA_HOME_ADDRESS`, `DOSSRA_HOME_CANTON` | privat mode only: the home address for "Mein Zuhause" and the canton for the tax links (`SZ`) |
| `DOSSRA_TIMEZONE` | time zone for schedules at fixed times, default `Europe/Zurich` |
| `DOSSRA_HASH_MAX_MB` | largest file read to find duplicates, default `4096`; `0` = only files read for their text anyway |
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

## 4. Install the licence key

Without a licence key Dossra does not index (search works, but finds nothing new). Open **System > Lizenz** and
paste the key you received, including the `BEGIN` and `END` lines. Command-line alternative:

```sh
sudo docker compose exec -T dossra dossra licence --install /dev/stdin < muster.licence
```

A test install can run without a key with `DOSSRA_ENV=lab` in `.env`. Details: [licensing.md](licensing.md).

## 5. Add the NAS as a source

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

A push to `main` publishes a new image (`sha-<commit>`, and `latest` only when that commit is still the current head of `main`) after the required CI jobs pass; failed or cancelled CI runs do not publish. To update:

- **Container Manager > Project > dossra > Action > Stop**, then **Image**: update `ghcr.io/bitsandbricks-ch/dossra`,
  then **Project > Action > Start**, or
- over SSH: `cd /volume1/docker/dossra && sudo docker compose pull && sudo docker compose up -d`.

On start, the new version updates the database tables itself (`dossra migrate`, see [migrations.md](migrations.md)).
Back up the database first (see Backup below): a migration cannot be undone at the office.

To pin a version, set `DOSSRA_VERSION=sha-1a2b3c4` in `.env`.

If the pull is refused, the image is still private on GitHub: in the organisation's **Packages > dossra > Package
settings**, set the visibility to public (the code is public anyway), or add `ghcr.io` with a token that has
`read:packages` under **Container Manager > Registry > Settings**.

## Postgres major upgrades

The database runs Postgres 19. A later major version (20, ...) cannot open the old data directly: dump with
`pg_dump` (see Backup), change the image tag, remove the `db-data` volume, start `db`, and load the dump.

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
DOSSRA_HOST=dossra.example.ch
```

No port is published then; Traefik serves `https://$DOSSRA_HOST` and secure cookies are on. Entry point and cert
resolver default to `websecure` and `myresolver` and can be changed with
`DOSSRA_TRAEFIK_ENTRYPOINT` and `DOSSRA_TRAEFIK_CERTRESOLVER`.

## Automatic deploy

Deploys are **pull-based**, so nothing on GitHub needs to reach the office network.

1. A push to `main` runs CI; only after the required CI jobs pass does `.github/workflows/image.yml` publish
   `ghcr.io/bitsandbricks-ch/dossra:sha-<commit>` (and `:latest` only if that commit is still the current head of
   `main`). Failed or cancelled CI runs do not publish an image.
2. Every 5 minutes, a systemd timer on a helper machine (any Linux box with `ssh` and `curl` that reaches the Docker
   host) runs `deploy/dossra-deploy.sh`. It reads the digest of `:latest` from ghcr.io. When it changed, it copies
   `docker-compose.yml` and `docker-compose.traefik.yml` from `main` to `DEPLOY_DIR` on the Docker host, runs
   `docker compose pull` and `up -d` there over SSH, removes old images, waits until the container is healthy, and
   optionally checks `HEALTH_URL`.
3. The production `.env` lives only on the Docker host, in `DEPLOY_DIR`.

Setup, once:

```sh
# On the Docker host, as a user in the docker group (here: deploy)
mkdir -p /opt/dossra
cp .env.example /opt/dossra/.env      # fill in POSTGRES_PASSWORD, admin, DOSSRA_SECRET_KEY, DOSSRA_HOST

# On the helper machine
sudo install -D -m 755 deploy/dossra-deploy.sh /opt/dossra-deploy/dossra-deploy.sh
sudo install -m 644 deploy/dossra-deploy.service deploy/dossra-deploy.timer /etc/systemd/system/
printf 'DEPLOY_SSH=deploy@192.168.1.20\nHEALTH_URL=https://dossra.example.ch/api/health\n' | sudo tee /etc/default/dossra-deploy
sudo systemctl daemon-reload && sudo systemctl enable --now dossra-deploy.timer
sudo systemctl start dossra-deploy.service && journalctl -u dossra-deploy -n 50   # first deploy
```

`DEPLOY_SSH` is required. The service runs as the local user `deploy` (change `User=` in the unit): its SSH key must
log in to `DEPLOY_SSH` without a prompt, and the Docker host must already be in that user's `known_hosts` under
exactly the name or IP used in `DEPLOY_SSH` (run `ssh <DEPLOY_SSH> true` once as that user). Other settings for
`/etc/default/dossra-deploy`: `DEPLOY_DIR` (default `/opt/dossra`), `HEALTH_URL`, `REPO`, `BRANCH`.

Force a deploy of the current image with `/opt/dossra-deploy/dossra-deploy.sh --force`. To roll back, set
`DOSSRA_VERSION=sha-1a2b3c4` in the Docker host's `.env` and run
`docker compose -f docker-compose.yml -f docker-compose.traefik.yml up -d` there.

The image must be public on ghcr.io for this (no login on the helper). GitHub has no API for that: set it once
under the organisation's **Packages > dossra > Package settings > Change visibility > Public**.

Mike's own lab is deployed from the infra repository instead, not with these files.

## CI

`.github/workflows/ci.yml` runs on every push and pull request:

- **backend**: `ruff check` and `pytest` (as root, with Samba installed, for the SMB end-to-end tests) against a
  Postgres 19 service, with the OCR tools installed.
- **web**: `npm ci` and `npm run build` in `web/` (skipped while there is no `web/package.json`).
- **docker**: builds the image, starts both containers with `docker compose`, checks health, sign-in and the OCR
  tools, restarts the server to prove `bootstrap` is idempotent, then removes everything.

- **workflows**: `actionlint` on the workflows and `shellcheck` on `deploy/*.sh`.

On a push to `main`, after `backend`, `web`, `docker` and `workflows` all pass, `.github/workflows/ci.yml` invokes
`.github/workflows/image.yml` to publish `sha-<commit>` to `ghcr.io` (adding `latest` only when that commit is still
the current head of `main`); failed or cancelled CI runs do not publish. The automation VM then deploys it (see
"Automatic deploy").
