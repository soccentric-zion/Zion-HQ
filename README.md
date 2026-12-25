# Zion-HQ

## Project Summary

Zion-HQ manages a fleet of Zion devices: pairing, telemetry, faults and alarms, logs, signed settings, updates in stages, backup, restore and factory reset. It consists of `api` (FastAPI), `agent-gateway` (the TLS port that devices connect to), `web` (Vue), PostgreSQL, Redis, S3-compatible storage and Keycloak for sign-in.

Devices open the connection. HQ never connects to a device.

- To deploy: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- To pair and update a device: [operator guide](https://github.com/soccentric-zion/Zion-OS/blob/master/docs/OPERATOR_GUIDE.md) in Zion-OS

## Feature Status

"Emulator" means tried with the real device image in the Xilinx emulator, by `make test-device-hq` in Zion-OS. Nothing was tried with a physical board yet.

| Feature | Status | Checked by |
|---|---|---|
| Devices, groups, roles, separate tenants | Implemented | `test_devices.py`, `test_rbac.py`, `test_tenant_isolation.py` |
| Pairing | Implemented | `test_pairing_tokens.py`, `make smoke`, emulator |
| Telemetry, health, faults and alarms | Implemented; alarm rules match faults only | `test_telemetry_router.py`, `test_device_reports.py`, `test_alarms_router.py`, emulator |
| Commands: logs, backup, restore, factory reset | Implemented | `test_device_commands.py`; backup also in the emulator |
| Signed settings | Implemented | `test_config_push.py`, emulator |
| Updates: checked packages, rollout in stages | Implemented | `test_artifacts.py`, `test_rollouts.py`, `make smoke` |
| Deployment, migrations, backup of HQ | Implemented | `make smoke` |
| Location of a device | No page | |

The tests are in `api/tests`.

## Tests and Commands

```bash
make help
make docker-test   # API, gateway and web tests in containers
make docker-lint
make smoke         # start the whole production stack from nothing and use it
```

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

- No physical device has been used with HQ yet.
- A device shows as offline after about 60 seconds without contact.
- HQ checks the hash and version of an update package, not whether it fits the board. The device refuses a package for another board.

## License

Dual licensed.

- **AGPL-3.0-only:** free for personal use, education, research and prototyping. You can also ship it if you publish your source as the [AGPL](LICENSE) requires.
- **Production license:** for products that keep their source closed, contact info@soccentric.com.

Third-party code in this repository keeps its own license.
