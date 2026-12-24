# Deploying Zion-HQ

One host with Docker Compose. `docker/docker-compose.yml` is the production stack; `infra/docker-compose.yml` is only for `make run` during development.

## Start

```bash
make deploy-init HOST=hq.example.com ADMIN_EMAIL=you@example.com
make deploy-up
```

`deploy-init` writes random secrets to `docker/.env` and a private CA with certificates to `docker/certs`. Both are git-ignored, and an existing `docker/.env` is never overwritten. `deploy-up` builds the images, starts everything and returns once it is healthy.

Then open `https://hq.example.com` and sign in with `ZIONHQ_ADMIN_EMAIL` and `ZIONHQ_ADMIN_INITIAL_PASSWORD` from `docker/.env`. You are asked for a new password.

| Port | Setting | Used by |
|---|---|---|
| 443 | `ZIONHQ_HTTPS_PORT` | Browsers: web app, API, sign-in |
| 9443 | `ZIONHQ_S3_PORT` | Devices and browsers: file upload and download with signed URLs |
| 50051 | `ZIONHQ_GATEWAY_PORT` | Devices |

Nothing else is published. To use other ports, set them when running `deploy-init`; the two public URLs in `docker/.env` contain them. Browsers and devices must reach HQ under exactly the names in `ZIONHQ_PUBLIC_URL` and `ZIONHQ_S3_PUBLIC_ENDPOINT_URL`: sign-in and upload signatures depend on them.

## Certificates

| File in `docker/certs` | Use |
|---|---|
| `ca.crt` | Give to devices at pairing; import in browsers |
| `ca.key` | Issues certificates. Keep it off the server |
| `web/tls.crt`, `web/tls.key` | Web app, API, file transfers |
| `gateway/tls.crt`, `gateway/tls.key` | Device port |
| `config-signing.key` | Signs settings sent to devices. If it is lost or replaced, every device must be paired again |

- More names or addresses: `docker/make-certs.sh hq.example.com 192.168.1.10`.
- Server certificates last 825 days. Run `make-certs.sh` again to renew them, then `make deploy-reload`. The CA is kept. The gateway loads the new files by itself.
- For a public CA, put its chain and key in the same files. Keys must be readable by group `ZIONHQ_TLS_GID` (mode 0640).

## What stops a start

With `ZIONHQ_ENV=production`, the default in the image, the API and the gateway exit and list every problem if a secret is empty, short or a development default, if a public URL is not `https://`, if cookies would not be `Secure`, or if the gateway has no certificate.

## Sign-in

The stack runs its own Keycloak under `/idp/`. The realm in `docker/keycloak/realm-zionhq.json` is imported once, when it does not exist yet; later changes to `ZIONHQ_OIDC_CLIENT_SECRET`, `ZIONHQ_PUBLIC_URL` or the first administrator must also be made in Keycloak. Its admin console is not public. Use the command line, for example to add a person, who must also be invited in HQ:

```bash
docker compose -f docker/docker-compose.yml exec keycloak bash
/opt/keycloak/bin/kcadm.sh config credentials --config /tmp/kc --server http://localhost:8080/idp --realm master --user admin
/opt/keycloak/bin/kcadm.sh create users --config /tmp/kc -r zionhq -s username=ana@example.com -s email=ana@example.com -s emailVerified=true -s enabled=true
/opt/keycloak/bin/kcadm.sh set-password --config /tmp/kc -r zionhq --username ana@example.com --temporary
```

The admin password is `ZIONHQ_KEYCLOAK_ADMIN_PASSWORD`.

## How long data is kept

| Setting in `docker/.env` | Default (days) | Applies to |
|---|---|---|
| `ZIONHQ_TELEMETRY_RETENTION_DAYS` | 90 | Telemetry |
| `ZIONHQ_HEALTH_RETENTION_DAYS` | 90 | Health reports |
| `ZIONHQ_EVENT_RETENTION_DAYS` | 365 | Events, cleared device alarms, config and update reports, refused frames |

0 keeps them for ever. Run `make deploy-up` after a change.

## Backup and restore

```bash
make deploy-backup                                   # to docker/backups/<time>
CONFIRM=yes docker/restore.sh docker/backups/<time>  # replaces the databases
```

A backup has both databases and the current version of every stored file. Copy it to another machine, encrypted, together with `docker/.env` and `docker/certs`: without those a restored HQ cannot serve its paired devices. Overwritten and deleted files can also be recovered from the bucket's older versions for 30 days.

Use the same Postgres major version to restore. Before a Postgres major upgrade, make a backup.

## Changing passwords

Edit `docker/.env` and run `make deploy-up`. This works for the application's database, Keycloak's database and the storage key, which are applied at every start. `ZIONHQ_DB_ADMIN_PASSWORD` is only read when the database is first created. A new `ZIONHQ_SESSION_SECRET_KEY` signs everybody out.

## Object storage image

MinIO stopped publishing container images. The stack pins the last public build (May 2025), which gets no security fixes. It is reachable only through the proxy, for GET and PUT inside the bucket. Any S3-compatible service can replace it.

## Check

`make smoke` starts a separate copy of this stack with generated secrets on free loopback ports, signs in, pairs a device, transfers a log file and an update package, renews certificates, backs up and restores, and removes the copy. It needs no settings and does not touch a running deployment. `KEEP=1 make smoke` leaves the copy running.
