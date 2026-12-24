#!/usr/bin/env bash
# Start the whole deployment stack from nothing, with generated secrets, and
# use it as an operator and a device would. See `make smoke`.
#
# Everything has its own compose project, volumes, free loopback ports and
# temporary directory, and all of it is removed at the end. KEEP=1 leaves it
# running for a look.
set -euo pipefail

docker_dir="$(cd "$(dirname "$0")/.." && pwd)"
project="${SMOKE_PROJECT:-zionhq-smoke-$$}"
work="$(mktemp -d)"
export ZIONHQ_IMAGE="${ZIONHQ_IMAGE:-zionhq-smoke}" ZIONHQ_TLS_DIR="$work/certs" ZIONHQ_BIND_ADDR=127.0.0.1
compose=(docker compose -p "$project" -f "$docker_dir/docker-compose.yml" --env-file "$work/env")

cleanup() {
    rc=$?
    trap - EXIT
    if [ "$rc" -ne 0 ] && [ -f "$work/env" ]; then
        "${compose[@]}" ps -a || true
        "${compose[@]}" logs --no-color --tail 40 || true
    fi
    if [ "${KEEP:-}" = 1 ]; then
        echo "left running: project $project, settings $work/env"
    else
        [ ! -f "$work/env" ] || "${compose[@]}" down -v --timeout 5 >/dev/null 2>&1 || true
        rm -rf "$work"
    fi
    if [ "$rc" -eq 0 ]; then echo "SMOKE PASS"; else echo "SMOKE FAIL"; fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

free_port() {
    local port
    while :; do
        port=$((20000 + RANDOM % 12000))
        [[ " $taken " == *" $port "* ]] && continue
        (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null || { echo "$port"; return; }
    done
}
taken=""
ZIONHQ_HTTPS_PORT="$(free_port)";   taken+=" $ZIONHQ_HTTPS_PORT"
ZIONHQ_S3_PORT="$(free_port)";      taken+=" $ZIONHQ_S3_PORT"
ZIONHQ_GATEWAY_PORT="$(free_port)"
export ZIONHQ_HTTPS_PORT ZIONHQ_S3_PORT ZIONHQ_GATEWAY_PORT

"$docker_dir/make-certs.sh" localhost
"$docker_dir/make-env.sh" localhost admin@example.com "$work/env"
# Non-default database settings, with characters that are special in URLs,
# SQL and Alembic's configuration.
sed -i -e 's/^ZIONHQ_DB_USER=.*/ZIONHQ_DB_USER=smoke-user/' -e 's/^ZIONHQ_DB_NAME=.*/ZIONHQ_DB_NAME=smoke_db/' \
    -e "s|^ZIONHQ_DB_PASSWORD=\(.*\)|ZIONHQ_DB_PASSWORD='p@/%:#\"\1'|" "$work/env"

nice "${compose[@]}" build --quiet
"${compose[@]}" up -d --wait --wait-timeout 300
# A second run of the start-up jobs must change nothing and succeed.
for job in db-init storage-init hq-init; do "${compose[@]}" run --rm -T "$job" >/dev/null; done

# Acts from outside the stack, through the published ports only.
docker run --rm --network host --read-only --cap-drop ALL \
    -v "$work/certs/ca.crt:/ca.crt:ro" \
    -v "$docker_dir/smoke/smoke_client.py:/app/agent-gateway/smoke_client.py:ro" \
    --env-file <(grep -E '^ZIONHQ_(PUBLIC_URL|S3_PUBLIC_ENDPOINT_URL|GATEWAY_PORT|ADMIN_[A-Z_]+)=' "$work/env") \
    -w /app/agent-gateway "$ZIONHQ_IMAGE-backend:latest" python smoke_client.py

# Production refuses unsafe settings, in the image as shipped.
if out="$(docker run --rm "$ZIONHQ_IMAGE-backend:latest" 2>&1)"; then
    echo "API started without any settings" >&2; exit 1
fi
grep -q "refusing to start with ZIONHQ_ENV=production" <<<"$out"
echo "ok: the image refuses to start without real settings"
