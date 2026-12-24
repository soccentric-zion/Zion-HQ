#!/usr/bin/env bash
# Back up the running deployment: both databases and the current version of
# every stored object. HQ keeps running.
#
#   docker/backup.sh [DIR]      default: docker/backups/<UTC time>
#
# The backup holds customer data and password hashes: store it encrypted. It
# does not hold docker/.env or docker/certs; keep a copy of those as well.
set -euo pipefail
umask 077
here="$(cd "$(dirname "$0")" && pwd)"
export COMPOSE_FILE="${COMPOSE_FILE:-$here/docker-compose.yml}"
export COMPOSE_ENV_FILES="${COMPOSE_ENV_FILES:-$here/.env}"

dir="${1:-$here/backups/$(date -u +%Y%m%dT%H%M%SZ)}"
[ ! -e "$dir" ] || { echo "$dir exists; not overwriting it" >&2; exit 1; }
mkdir -p "$dir/objects"
dir="$(cd "$dir" && pwd)"

app_db="$(docker compose run --rm -T --no-deps --entrypoint printenv db-init ZIONHQ_DB_NAME)"
# The databases first: an object uploaded meanwhile is then extra, never missing.
docker compose exec -T postgres pg_dump -U postgres -Fc -d "$app_db" > "$dir/hq.dump"
docker compose exec -T postgres pg_dump -U postgres -Fc -d keycloak > "$dir/keycloak.dump"
docker compose run --rm -T --no-deps --user "$(id -u):$(id -g)" -v "$dir/objects:/backup" storage-init \
    /init/storage-init.sh backup
touch "$dir/complete"
echo "backup written to $dir"
