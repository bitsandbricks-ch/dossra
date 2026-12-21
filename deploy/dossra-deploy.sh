#!/usr/bin/env bash
# Pull-based deploy for Dossra, run every few minutes by a systemd timer on a small helper machine (any Linux box
# with ssh and curl that can reach the Docker host).
#
# 1. Asks ghcr.io for the digest of ghcr.io/bitsandbricks-ch/dossra:latest (public, no login).
# 2. If it differs from the last deployed one (or with --force): copies the compose files from GitHub to the
#    Docker host, then runs docker compose pull + up there over SSH, and removes old images (the disk is small).
# 3. Waits until the dossra container is healthy, then remembers the digest.
#
# The production .env lives only on the Docker host, in DEPLOY_DIR. Settings below can be overridden in
# /etc/default/dossra-deploy. Setup: docs/install.md, "Automatic deploy".
set -euo pipefail

REPO="${REPO:-bitsandbricks-ch/dossra}"
BRANCH="${BRANCH:-main}"
# Required: user@host of the Docker host. Use the IP or a name that the deploy user's known_hosts already lists.
DEPLOY_SSH="${DEPLOY_SSH:?set DEPLOY_SSH (e.g. deploy@192.168.1.20) in /etc/default/dossra-deploy}"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/dossra}"
HEALTH_URL="${HEALTH_URL:-}"  # optional, e.g. https://dossra.example.ch/api/health
STATE_FILE="${STATE_FILE:-/var/lib/dossra-deploy/last-digest}"
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.traefik.yml"

log() { echo "$(date '+%F %T') $*"; }

latest_digest() {
    local token
    token=$(curl -fsS "https://ghcr.io/token?scope=repository:${REPO}:pull" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')
    curl -fsSI -H "Authorization: Bearer ${token}" \
        -H "Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json" \
        "https://ghcr.io/v2/${REPO}/manifests/latest" | tr -d '\r' | awk 'tolower($1) == "docker-content-digest:" {print $2}'
}

main() {
    local digest last=""
    digest=$(latest_digest)
    if [ -z "$digest" ]; then
        log "could not read the image digest from ghcr.io"
        exit 1
    fi
    [ -f "$STATE_FILE" ] && last=$(cat "$STATE_FILE")
    if [ "$digest" = "$last" ] && [ "${1:-}" != "--force" ]; then
        exit 0
    fi
    log "deploying ${digest} (was ${last:-nothing})"

    local tmp
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    for f in docker-compose.yml docker-compose.traefik.yml; do
        curl -fsS -o "$tmp/$f" "https://raw.githubusercontent.com/${REPO}/${BRANCH}/$f"
    done
    scp -q "$tmp/docker-compose.yml" "$tmp/docker-compose.traefik.yml" "${DEPLOY_SSH}:${DEPLOY_DIR}/"

    # shellcheck disable=SC2029  # the command is meant to expand here, on the automation VM
    ssh "$DEPLOY_SSH" "set -e; cd '${DEPLOY_DIR}'; test -f .env || { echo 'missing .env in ${DEPLOY_DIR}'; exit 1; };
        ${COMPOSE} pull --quiet; ${COMPOSE} up -d --remove-orphans; docker image prune -f >/dev/null"

    local state=""
    for _ in $(seq 1 90); do
        # shellcheck disable=SC2029
        state=$(ssh "$DEPLOY_SSH" "cd '${DEPLOY_DIR}' && ${COMPOSE} ps --format '{{.Health}}' dossra")
        [ "$state" = "healthy" ] && break
        sleep 2
    done
    if [ "$state" != "healthy" ]; then
        log "dossra did not become healthy (state: ${state:-none}); last log lines:"
        # shellcheck disable=SC2029
        ssh "$DEPLOY_SSH" "cd '${DEPLOY_DIR}' && ${COMPOSE} logs --tail 100 dossra" || true
        exit 1
    fi
    if [ -n "$HEALTH_URL" ] && ! curl -fsS --max-time 10 "$HEALTH_URL" >/dev/null; then
        log "container is healthy, but ${HEALTH_URL} does not answer yet (DNS or Traefik?)"
    fi
    mkdir -p "$(dirname "$STATE_FILE")"
    echo "$digest" > "$STATE_FILE"
    log "deployed ${digest}"
}

main "$@"
