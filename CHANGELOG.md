# Changelog

Notable changes to this repository, newest first.

## Unreleased

- Add the proprietary license notice, contributing guide, security policy and this changelog.

## 2026-12-27

- Standardise README and add getting started guide and system diagram

## 2026-12-24

- README: describe what HQ does and how it was checked; it was still called planned
- G15: agent.proto states the form and length of command_id
- G27: check browser uploads are allowed from the web app only; pass retention settings through compose
- Remove a stray browser log
- G26: smoke test drives the simulated device, including a backup requested from HQ
- G22: retention for telemetry, health, events and refused frames; disable stored telemetry_threshold rules
- G26: smoke test covers update package upload and verification
- Docs: README status of fleet views, updates and config push
- G24: answer 409, not 500, for a device name already in use

## 2026-12-23

- G22: leave rollout decisions to the API worker, ignore late acks of earlier tries, mark refused devices offline before closing
- G22: simulated device with TLS, durable spool, commands and config; gateway README
- G26, G28: backup and restore, certificate renewal check, deployment guide
- G23, G24: web pages for config push, updates, events, alarms and command history
- G26, G27: deployment stack with TLS proxy, one-shot migrations and bucket, Keycloak realm, pinned images, and make smoke
- G24: device reports, command history and alarms API; roles checked for every route
- G24: staged update rollouts with automatic halt
- G24: update artifact upload with server-side verification
- G27: sign object storage URLs for the public address; reach the identity provider internally
- G22: store durable frames once and ack after commit; deliver commands and config; single-use pairing with distinct errors; connection limits
- G24: tables for update artifacts, staged rollouts and device groups
- G25, G28: one set of database variables, and refuse unsafe production settings
- G24: signed config push API with revisions, status and role checks
- G21: TLS on the device port, required outside dev, with certificate reload
- G23: mount the backups router, add the missing device routes, confirm restore and factory reset
- G22: tables for durable device frames, command delivery state and config push
- G22: regenerate agent proto modules, add make proto and a staleness test
- proto: durable delivery, identity, alarms, config push and update progress
- Switch license from MIT to AGPL-3.0, with a production license option

## 2026-12-04

- fix(agent-gateway): regenerate protobuf modules
- ci: build and test in containers without sudo
- build: no-sudo setup; .basecamp.yml runs make only
- ci: add Docker Compose where the build needs it [skip ci]
- ci: install docker-buildx for BuildKit builds [skip ci]
- ci: set up Basecamp pipeline for a clean runner [skip ci]

## 2026-12-03

- Add Basecamp pipeline [skip ci]

## 2026-12-02

- build: make the Docker build the default make target

## 2026-12-01

- Initial public release of Zion-HQ
