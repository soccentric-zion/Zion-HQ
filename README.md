# Zion-HQ

Fleet management application for Zion devices (AMD Kria KV260 and KR260).

Zion-HQ is a web application with a Python API, a gRPC gateway for devices and a Vue front end. Operators use it to pair devices, follow their health, change settings, and install updates in stages. It runs on a Linux server. Devices connect to it; HQ never connects to a device.

## Features

- Pairing with one-time tokens; credentials that can be replaced or revoked
- Device groups, online status, telemetry, health, events, faults and alarms
- Settings sent to devices, signed with an Ed25519 key
- Update artifacts and staged rollouts that can be paused, resumed or cancelled
- Backup, restore and factory reset of a device; log bundles
- Users with roles, sign-in through Keycloak (OpenID Connect), separate tenants, audit log
- Production stack with TLS, backup and restore scripts

## Status

Pairing, telemetry, settings and backup were tried with the real device image in the Xilinx emulator (`make test-device-hq` in `Zion-OS`). They **have not been confirmed on a physical board**.

Known gaps:

- Alarm rules react to faults only, not to telemetry values.
- HQ checks the hash and version of an update, not whether it fits the board type. Choose the right file yourself.
- There is no page for device location.
- The pinned MinIO image gets no more security fixes. Any S3-compatible service can replace it.

## Quick start (development)

You need:

- A Linux PC with Docker and Docker Compose, usable without `sudo`
- Python 3.12 or later
- Node.js 22.18 or later in the 22 series, or 24.12 or later
- GNU Make, Git and curl

```bash
git clone https://github.com/soccentric-zion/Zion-HQ.git
cd Zion-HQ
make doctor
make install
make run
make seed EMAIL=admin@example.com
```

`make run` starts the containers, applies the migrations and starts the API, gateway and web app in the background. It then prints the addresses and the development login. `make seed` links that account to a tenant; run it once. Open the printed web address, not `localhost`, because sign-in returns to it.

| Port | Development service |
|---|---|
| 5173 | Web app (development server) |
| 8000 | REST API |
| 50051 | Agent gateway (gRPC) |
| 5432 | PostgreSQL (this PC only) |
| 9000, 9001 | MinIO; the console is open to this PC only |
| 6379 | Redis (this PC only) |
| 8081 | Keycloak |

Use the development setup only on a trusted network.

## Production

The server needs only Docker with Compose, Make and a DNS name or address that devices and browsers can reach.

```bash
make deploy-init HOST=hq.example.com ADMIN_EMAIL=you@example.com
make deploy-up
```

`deploy-init` writes `docker/.env` with random secrets, and trial certificates in `docker/certs`. It never overwrites them. Keep both private and back them up. Replace the trial certificates for real use.

| Port | Used by |
|---|---|
| 443 | Browsers: web app, API and sign-in |
| 9443 | Devices and browsers: file transfer with signed URLs |
| 50051 | Devices: gateway with TLS |

In production HQ refuses to start with weak or default secrets, addresses without `https`, or missing gateway TLS files. [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) covers certificates, backup, restore and upgrades.

## Pairing a device

1. Create a device in the web app. HQ shows a pairing token once; it is valid for 15 minutes.
2. Enter the gateway address and the token on the device.
3. The device connects to port 50051 with TLS. HQ returns a device ID, a credential and the public key for signed settings.
4. The device appears online. HQ shows it offline after about 60 seconds without a heartbeat.

If you change the settings signing key, all devices must be paired again. To try pairing without a board, use the simulated device described in [agent-gateway/README.md](agent-gateway/README.md).

## Configuration

Production values are in `docker/.env`. All settings have the prefix `ZIONHQ_` and are defined in `api/app/config.py` and `agent-gateway/gateway/config.py`. The ones you are most likely to change:

| Variable | Meaning |
|---|---|
| `ZIONHQ_PUBLIC_URL` | Address of the web app; browsers must use exactly this name |
| `ZIONHQ_S3_PUBLIC_ENDPOINT_URL` | Address for file transfer, as devices reach it |
| `ZIONHQ_HTTPS_PORT`, `ZIONHQ_S3_PORT` | Published ports (443, 9443); set them when you run `deploy-init` |
| `ZIONHQ_PAIRING_TOKEN_TTL_SECONDS` | Life of a pairing token (900) |

Telemetry and health data are kept for 90 days and events for 365 days by default.

## Commands

| Command | What it does |
|---|---|
| `make doctor` | Check that Docker, Python and Node are installed |
| `make install` | Install the Python and web dependencies |
| `make run` | Start the development setup in the background |
| `make seed EMAIL=<email>` | Create the first tenant and administrator (development) |
| `make logs` | Follow the logs of the background services |
| `make stop` | Stop the API, gateway and web app |
| `make db-down` | Stop the containers; data is kept |
| `make migrate` | Apply the database migrations |
| `make test` | Run the API, gateway and web tests |
| `make lint` | Check the Python and web code |
| `make docker-test`, `make docker-lint` | The same checks in containers |
| `make build` | Build the backend and web images (same as `make`) |
| `make proto` | Regenerate the Python code from `proto/` |
| `make smoke` | Start a temporary production stack, sign in, pair a device and upload a file |
| `make deploy-init`, `make deploy-up` | Prepare and start the production stack |
| `make deploy-ps`, `make deploy-logs` | Show its state and logs |
| `make deploy-backup` | Back up databases and files to `docker/backups` |
| `make deploy-reload` | Load renewed certificates |
| `make deploy-down` | Stop the production stack; data is kept |
| `make ci` | Setup, image build, tests and lint in containers |
| `make clean` | Remove dependencies, caches and logs |
| `make help` | List all targets |

## Testing

`make test` needs the development containers (`make db-up`). `make docker-test` needs only Docker: it starts its own temporary PostgreSQL and MinIO. `make smoke` tests the production stack. To test with the real device image, run `make test-device-hq` in `Zion-OS`.

## Repository layout

| Path | Contents |
|---|---|
| `api/` | FastAPI service and tests |
| `agent-gateway/` | gRPC gateway for devices, test client and tests |
| `web/` | Vue web app |
| `proto/` | Device protocol (`agent.proto`) |
| `migrations/` | Alembic database migrations |
| `infra/` | Compose file for development services |
| `docker/` | Production stack, images, backup and restore |
| `tools/` | Repository checks |
| `docs/` | Overview and diagram |

## How it fits

![How Zion-HQ fits in](docs/diagrams/system.drawio.svg)

Devices open the connection: the istate daemon of Zion-Instrumentation connects to the agent gateway over gRPC with TLS. HQ never connects to a device.

## Documentation

- [Deployment guide](docs/DEPLOYMENT.md)
- [Operator guide](https://github.com/soccentric-zion/Zion-OS/blob/master/docs/OPERATOR_GUIDE.md) (in Zion-OS)
- [Agent gateway](agent-gateway/README.md)
- [Overview](docs/overview.md)
- [Getting started](docs/getting-started.md)
- [Changelog](CHANGELOG.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems as described in [SECURITY.md](SECURITY.md), not in a public issue.

## License

Dual licensed: AGPL-3.0-only ([LICENSE](LICENSE)) or a [proprietary license](LICENSE-PROPRIETARY.md). Third-party code keeps its own license.
