# Getting started with Zion-HQ

## Prerequisites

- Docker with Compose, Python 3, Node.js and Make (`make doctor` checks).

## Build

```bash
make build   # backend and web Docker images
```

## Run

```bash
make install
make run      # development: db, api, agent-gateway and web
make stop
```

For production see [DEPLOYMENT.md](DEPLOYMENT.md): `make deploy-init HOST=<name> ADMIN_EMAIL=<email>`, then `make deploy-up`.

## Test

```bash
make docker-test   # API, gateway and web tests in containers
make docker-lint
make smoke         # start the production stack and use it
```

## Troubleshooting

- Without a config signing key, `POST /devices/{id}/config` answers 503.
- A changed signing key means pairing every device again.
- Nothing has been tried with a physical board yet.
