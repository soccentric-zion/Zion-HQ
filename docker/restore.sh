#!/usr/bin/env bash
# Replace the databases of the deployment with a backup, and put its objects
# back. Everything recorded since the backup is lost. HQ is stopped meanwhile.
#
#   CONFIRM=yes docker/restore.sh DIR
#
# On a new machine: put docker/.env and docker/certs back, `make deploy-up`,
# then restore.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
export COMPOSE_FILE="${COMPOSE_FILE:-$here/docker-compose.yml}"
export COMPOSE_ENV_FILES="${COMPOSE_ENV_FILES:-$here/.env}"

[ $# -eq 1 ] || { sed -n '2,8s/^# \{0,1\}//p' "$0"; exit 2; }
[ -f "$1/complete" ] || { echo "$1 is not a complete backup" >&2; exit 1; }
[ "${CONFIRM:-}" = yes ] || { echo "this replaces all current data; set CONFIRM=yes to go on" >&2; exit 1; }
dir="$(cd "$1" && pwd)"

app_db="$(docker compose run --rm -T --no-deps --entrypoint printenv db-init ZIONHQ_DB_NAME)"
docker compose stop web gateway api keycloak
restore() {
    docker compose exec -T postgres \
        pg_restore -U postgres --clean --if-exists --single-transaction -d "$1" < "$2"
}
restore "$app_db" "$dir/hq.dump"
restore keycloak "$dir/keycloak.dump"
docker compose run --rm -T --no-deps --user "$(id -u):$(id -g)" -v "$dir/objects:/backup:ro" storage-init \
    /init/storage-init.sh restore
docker compose up -d --wait --wait-timeout 300
echo "restored from $dir"
