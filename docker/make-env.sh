#!/usr/bin/env bash
# Write the deployment settings with freshly generated secrets.
#
#   docker/make-env.sh HOST ADMIN_EMAIL [FILE]      default FILE: docker/.env
#
# Never overwrites FILE. Ports come from ZIONHQ_HTTPS_PORT, ZIONHQ_S3_PORT and
# ZIONHQ_GATEWAY_PORT if set.
set -euo pipefail
umask 077

[ $# -ge 2 ] || { sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 2; }
host="$1"; email="$2"; file="${3:-$(cd "$(dirname "$0")" && pwd)/.env}"
[[ $host =~ ^[A-Za-z0-9.-]+$ ]] || { echo "not a host name: $host" >&2; exit 2; }
[[ $email =~ ^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$ ]] || { echo "not an email address: $email" >&2; exit 2; }
[ ! -e "$file" ] || { echo "$file exists; not overwriting it" >&2; exit 1; }
https="${ZIONHQ_HTTPS_PORT:-443}"; s3="${ZIONHQ_S3_PORT:-9443}"; gateway="${ZIONHQ_GATEWAY_PORT:-50051}"
secret() { openssl rand -hex 24; }
port_suffix() { [ "$1" = 443 ] || printf ':%s' "$1"; }

set -o noclobber
cat > "$file" <<ENV
# Zion-HQ deployment settings. Holds secrets: keep it private and backed up.
ZIONHQ_PUBLIC_URL=https://$host$(port_suffix "$https")
ZIONHQ_S3_PUBLIC_ENDPOINT_URL=https://$host$(port_suffix "$s3")
ZIONHQ_HTTPS_PORT=$https
ZIONHQ_S3_PORT=$s3
ZIONHQ_GATEWAY_PORT=$gateway

# Group that owns the private keys in ZIONHQ_TLS_DIR (default docker/certs).
ZIONHQ_TLS_GID=$(id -g)

# First administrator. The password must be changed at the first sign-in.
ZIONHQ_ADMIN_EMAIL=${email,,}
ZIONHQ_ADMIN_INITIAL_PASSWORD=$(secret)

# Database
ZIONHQ_DB_ADMIN_PASSWORD=$(secret)
ZIONHQ_DB_USER=zionhq
ZIONHQ_DB_PASSWORD=$(secret)
ZIONHQ_DB_NAME=zionhq

# Object storage
ZIONHQ_S3_ADMIN_PASSWORD=$(secret)
ZIONHQ_S3_BUCKET=zionhq
ZIONHQ_S3_ACCESS_KEY=zionhq-app
ZIONHQ_S3_SECRET_KEY=$(secret)

# Sign-in
ZIONHQ_KEYCLOAK_DB_PASSWORD=$(secret)
ZIONHQ_KEYCLOAK_ADMIN_PASSWORD=$(secret)
ZIONHQ_OIDC_CLIENT_SECRET=$(secret)
ZIONHQ_SESSION_SECRET_KEY=$(secret)
ENV
echo "settings written to $file"
