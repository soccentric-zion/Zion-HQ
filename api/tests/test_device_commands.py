import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.backup import Backup
from app.models.device import Device
from app.models.enums import CommandKind, PairingState, UserRole
from app.models.pending_command import PendingCommand
from tests.factories import login_as, make_tenant, make_user


async def _setup(db_session, client, role=UserRole.admin, state=PairingState.authorized):
    tenant = await make_tenant(db_session)
    user = await make_user(db_session, tenant, role)
    device = Device(tenant_id=tenant.id, name="kv260-line-1", pairing_state=state)
    db_session.add(device)
    await db_session.flush()
    backup = Backup(
        device_id=device.id,
        storage_url=f"backup/{device.id}/{uuid.uuid4()}",
        size_bytes=10,
        created_at=datetime.now(UTC),
    )
    db_session.add(backup)
    await db_session.commit()
    login_as(client, user)
    return device, backup


async def _commands(db_session):
    return (await db_session.execute(select(PendingCommand))).scalars().all()


async def test_take_backup_queues_a_command_and_audits(client, db_session):
    device, _ = await _setup(db_session, client, UserRole.operator)
    resp = await client.post(f"/devices/{device.id}/backups")
    assert resp.status_code == 202
    (cmd,) = await _commands(db_session)
    assert cmd.command_id == resp.json()["command_id"]
    assert cmd.kind is CommandKind.take_backup_now
    (entry,) = (await db_session.execute(select(AuditLog))).scalars().all()
    assert entry.action == "device.backup.request"
    assert entry.target_device_id == device.id


async def test_restore_needs_the_device_name(client, db_session):
    device, backup = await _setup(db_session, client)
    url = f"/devices/{device.id}/backups/{backup.id}/restore"
    assert (await client.post(url)).status_code == 422
    assert (await client.post(url, json={"confirm_name": "other"})).status_code == 400
    assert await _commands(db_session) == []


async def test_same_backup_can_be_restored_twice(client, db_session):
    device, backup = await _setup(db_session, client)
    url = f"/devices/{device.id}/backups/{backup.id}/restore"
    ids = set()
    for _ in range(2):
        resp = await client.post(url, json={"confirm_name": device.name})
        assert resp.status_code == 202
        ids.add(resp.json()["command_id"])
    assert len(ids) == 2
    # agent-gateway reads the backup id from the second field.
    assert {i.split(":")[1] for i in ids} == {str(backup.id)}
    assert {c.payload["storage_key"] for c in await _commands(db_session)} == {backup.storage_url}


async def test_factory_reset_needs_the_device_name(client, db_session):
    device, _ = await _setup(db_session, client)
    url = f"/devices/{device.id}/factory-reset"
    assert (await client.post(url)).status_code == 422
    assert (await client.post(url, json={"confirm_name": "nope"})).status_code == 400
    assert await _commands(db_session) == []

    resp = await client.post(url, json={"confirm_name": device.name})
    assert resp.status_code == 202
    (cmd,) = await _commands(db_session)
    assert cmd.kind is CommandKind.factory_reset


@pytest.mark.parametrize(
    "state", [PairingState.pending, PairingState.disabled, PairingState.revoked]
)
async def test_unauthorized_device_gets_no_commands(client, db_session, state):
    device, _ = await _setup(db_session, client, state=state)
    resp = await client.post(
        f"/devices/{device.id}/factory-reset", json={"confirm_name": device.name}
    )
    assert resp.status_code == 409
    assert await _commands(db_session) == []


async def test_disable_then_enable(client, db_session):
    device, _ = await _setup(db_session, client)
    resp = await client.post(f"/devices/{device.id}/disable")
    assert resp.status_code == 200
    assert resp.json()["pairing_state"] == "disabled"
    assert (await client.post(f"/devices/{device.id}/disable")).status_code == 409
    resp = await client.post(f"/devices/{device.id}/enable")
    assert resp.json()["pairing_state"] == "authorized"
    assert (await client.post(f"/devices/{device.id}/enable")).status_code == 409


async def test_enable_cannot_revive_a_revoked_device(client, db_session):
    device, _ = await _setup(db_session, client, state=PairingState.revoked)
    assert (await client.post(f"/devices/{device.id}/enable")).status_code == 409
