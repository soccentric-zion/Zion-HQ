# Zion-HQ

## Overview

Zion-HQ manages a fleet of Zion devices: pairing, telemetry, alarms, logs, signed settings and staged updates. It is a cloud application made of a FastAPI API, a TLS agent gateway and a Vue web app, using PostgreSQL, Redis, S3 storage and Keycloak.

## How it fits

![How Zion-HQ fits in](docs/diagrams/system.drawio.svg)

Devices open the connection: the istate daemon of Zion-Instrumentation connects to the agent gateway over gRPC with TLS. HQ never connects to a device.

## Getting started

See [Getting started](docs/getting-started.md).

Background and reference: [docs/overview.md](docs/overview.md).

## License

Dual licensed: AGPL-3.0-only (see [LICENSE](LICENSE)), or a production license for closed-source products (contact info@soccentric.com). Third-party code keeps its own license.
