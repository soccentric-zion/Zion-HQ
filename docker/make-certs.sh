#!/usr/bin/env bash
# Private CA and server certificates for a trial or a closed network.
#
#   docker/make-certs.sh hq.example.com [192.168.1.10 ...]
#
# Writes to docker/certs (git-ignored), or $ZIONHQ_TLS_DIR:
#   ca.crt                 give this to devices at pairing, and to browsers
#   ca.key                 signs new certificates; move it off the server
#   web/tls.crt, .key      web app, API and object storage
#   gateway/tls.crt, .key  device gateway
#   config-signing.key     signs settings sent to devices; .pub is given to them
# Run again to renew the server certificates: the CA and the signing key are
# kept, so paired devices keep working. The gateway picks new files up by
# itself; the proxy needs `make deploy-reload`. For a public CA, put its
# certificate chain and key in the same places instead.
set -euo pipefail
umask 077

[ $# -ge 1 ] || { sed -n '2,17s/^# \{0,1\}//p' "$0"; exit 2; }
command -v openssl >/dev/null || { echo "openssl not found" >&2; exit 1; }

dir="${ZIONHQ_TLS_DIR:-$(cd "$(dirname "$0")" && pwd)/certs}"
mkdir -p "$dir"

san=""
for name in "$@"; do
    [[ $name =~ ^[A-Za-z0-9.:-]+$ ]] || { echo "not a host name or IP address: $name" >&2; exit 2; }
    if [[ $name =~ ^[0-9.]+$ || $name == *:* ]]; then san+=",IP:$name"; else san+=",DNS:$name"; fi
done
san="${san#,}"

if [ ! -f "$dir/ca.key" ] && [ -f "$dir/ca.crt" ]; then
    echo "$dir/ca.crt has no ca.key here; bring the key back to issue certificates" >&2; exit 1
fi
if [ ! -f "$dir/ca.key" ]; then
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 -days 3650 \
        -subj "/CN=Zion-HQ private CA" \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -keyout "$dir/ca.key" -out "$dir/ca.crt" 2>/dev/null
fi

if [ ! -f "$dir/config-signing.key" ]; then
    openssl genpkey -algorithm ed25519 -out "$dir/config-signing.key"
    openssl pkey -in "$dir/config-signing.key" -pubout -out "$dir/config-signing.pub"
fi
# The containers read keys through the group (ZIONHQ_TLS_GID).
chmod 0640 "$dir/config-signing.key"; chmod 0644 "$dir/config-signing.pub"

for service in web gateway; do
    mkdir -p "$dir/$service"
    tmp="$(mktemp -d "$dir/.new.XXXXXX")"
    trap 'rm -rf "$tmp"' EXIT
    cat > "$tmp/ext" <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=$san
authorityKeyIdentifier=keyid
EXT
    openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 \
        -subj "/CN=Zion-HQ $service" -keyout "$tmp/key" -out "$tmp/csr" 2>/dev/null
    openssl x509 -req -in "$tmp/csr" -CA "$dir/ca.crt" -CAkey "$dir/ca.key" -sha256 -days 825 \
        -set_serial "0x$(openssl rand -hex 16)" -extfile "$tmp/ext" -out "$tmp/crt" 2>/dev/null
    openssl verify -CAfile "$dir/ca.crt" "$tmp/crt" >/dev/null
    chmod 0640 "$tmp/key"; chmod 0644 "$tmp/crt"
    mv -f "$tmp/key" "$dir/$service/tls.key"; mv -f "$tmp/crt" "$dir/$service/tls.crt"
    chmod 0750 "$dir/$service"
    rm -rf "$tmp"
done
chmod 0755 "$dir"; chmod 0644 "$dir/ca.crt"
echo "certificates for $san written to $dir"
