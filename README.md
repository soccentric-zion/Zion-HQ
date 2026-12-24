# Zion-HQ

## Project Summary

Destructive workflows should remain behind an explicitly controlled test tenant and device.

Until the planning documents identify runnable services and repeatable checks, the feature rows are requirements inventory rather than acceptance results. This keeps cloud and device-side responsibilities distinguishable during implementation.

Zion-HQ is the planned cloud fleet-management application for Zion devices. The existing project description names the intended operator scope: viewing devices remotely, managing pairing and authorization, and running fleet operations such as telemetry, faults and alarms, logs, over-the-air updates, backup and restore, provisioning, factory reset, disable, and location. The repository tree adds `agent-gateway`, `api`, `infra`, `migrations`, `proto`, and `web` surfaces, plus Alembic configuration and a Makefile. Those names suggest service boundaries with an API, persistence migrations, protocol definitions, infrastructure, a web layer, and a gateway, but names alone are not enough to claim working workflows. The existing status is explicitly planning and points to `PLAN.md` and `ARCHITECTURE.md`, which should remain authoritative. This README preserves that caution while making the repository inventory visible. Feature rows therefore use `Unknown` or `Planned` where the scan cannot prove implementation, and test claims are limited to evidence that can be located. A useful first pass is to inspect the web and API manifests, read migration definitions, identify entry points, and run the Makefile checks. Cloud credentials, external services, device connectivity, authorization policy, OTA signing, and destructive operations require explicit setup and review. Zion-HQ is not the same component as Zion-Server: Server is the local orchestration/data plane, while HQ is intended to become the remote fleet-management plane.

## Feature Status

| # | Name / Description | Implemented? | Test Coverage? | Manual Test |
|---:|---|---|---|---|
| 1 | Repository layout for API, web, gateway, infra, proto, and migrations | Implemented | Tests not identified in top-level scan | [ ] Manual verification required |
| 2 | Remote device/fleet views | Implemented | `api/tests/test_devices.py`, `test_device_reports.py`, browser walk-through | [ ] Manual verification required |
| 3 | Pairing and authorization management | Planned | Not established | [ ] Manual verification required |
| 4 | Telemetry collection and presentation | Planned | Not established | [ ] Manual verification required |
| 5 | Faults and alarms | Implemented; alarm rules match faults only | `api/tests/test_device_reports.py`, `test_alarms_router.py` | [ ] Manual verification required |
| 6 | Remote log access | Planned | Not established | [ ] Manual verification required |
| 7 | OTA orchestration: verified artifacts and staged rollouts | Implemented | `api/tests/test_artifacts.py`, `test_rollouts.py`; not tried on a board | [ ] Manual verification required |
| 8 | Backup and restore | Planned | Not established | [ ] Manual verification required |
| 9 | Provisioning and factory reset | Planned | Not established | [ ] Manual verification required |
| 10 | Disable and location operations | Planned | Not established | [ ] Manual verification required |
| 11 | Database migrations via Alembic configuration | Implemented | `make smoke` | [ ] Manual verification required |
| 12 | Cloud deployment/infrastructure definitions | Implemented | `make smoke` | [ ] Manual verification required |
| 13 | Signed configuration push | Implemented | `api/tests/test_config_push.py`; not tried on a board | [ ] Manual verification required |

## Tests and Commands

```bash
cat PLAN.md ARCHITECTURE.md
make help
make docker-test   # API, gateway and web tests in containers
make smoke         # start the whole production stack from nothing and use it
```

To deploy, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

Use package-specific commands after inspecting the API and web manifests.

## Configuration push

The API signs configuration with an Ed25519 key (`ZIONHQ_CONFIG_SIGNING_KEY_FILE`, or
`ZIONHQ_CONFIG_SIGNING_KEY`). Without it `POST /devices/{id}/config` answers 503. A device learns
the public key only when it pairs, so a changed key means pairing every device again.

## Retention

The API deletes old device reports, one replica at a time. Days to keep, 0 for ever:
`ZIONHQ_TELEMETRY_RETENTION_DAYS` (90), `ZIONHQ_HEALTH_RETENTION_DAYS` (90; the last report always
stays) and `ZIONHQ_EVENT_RETENTION_DAYS` (365; events, cleared device alarms, config and update
reports, refused frames).

## Limitations

No physical device has been used with HQ yet: config push, updates, backup, restore and factory reset are tested against test clients only. The location operation has no page.

## Detailed Reference

The retained planning overview below contains the original project-status links and scope statement.
# Zion-HQ

Cloud fleet-management app for Zion devices — view devices remotely, manage
pairing/authorization, and run fleet operations (telemetry, faults/alarms,
logs, OTA updates, backup/restore, provisioning, factory reset, disable,
location).

Status: **planning**. See [PLAN.md](PLAN.md) and [ARCHITECTURE.md](ARCHITECTURE.md).

## License

Dual licensed.

- **AGPL-3.0-only:** free for personal use, education, research and prototyping. You can also ship it if you publish your source as the [AGPL](LICENSE) requires.
- **Production license:** for products that keep their source closed, contact info@soccentric.com.

Third-party code in this repository keeps its own license.
