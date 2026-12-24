"""The simulated device against a real gateway, storage included."""

import asyncio
import base64
import hashlib
from contextlib import asynccontextmanager

import grpc
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import func, select

from app.models.backup import Backup
from app.models.config_push import ConfigPush
from app.models.device_report import DeviceEvent, DeviceUpdateProgress
from app.models.enums import CommandKind, CommandStatus, ConfigPushStatus
from app.models.fault import Fault
from app.models.pending_command import PendingCommand
from app.models.telemetry import TelemetrySample
from app.services.storage import presigned_upload_url
from test_client.client import PairingFailed, SimulatedDevice
from tests.certs import TestCA
from tests.factories import make_pending_device_with_pairing_token, make_tenant
from tests.test_delivery import _put
from zionhq import agent_pb2 as pb


@asynccontextmanager
async def running(device: SimulatedDevice):
    task = asyncio.create_task(device.run())
    try:
        yield task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _until(session, row, done, timeout: float = 15) -> None:
    async with asyncio.timeout(timeout):
        while not done(row):
            await asyncio.sleep(0.05)
            await session.refresh(row)


async def _command(session, device, kind, command_id, **payload) -> PendingCommand:
    row = PendingCommand(device_id=device.id, kind=kind, command_id=command_id, payload=payload)
    session.add(row)
    await session.commit()
    return row


def _answered(row) -> bool:
    return row.status in (CommandStatus.succeeded, CommandStatus.failed)


async def test_over_tls_with_a_failing_link_nothing_is_lost(start_gateway, db_session, tmp_path):
    ca = TestCA()
    cert, key = ca.issue(tmp_path)
    (tmp_path / "ca.crt").write_bytes(ca.pem)
    gateway = await start_gateway(tls_cert_file=cert, tls_key_file=key)
    row, token = await make_pending_device_with_pairing_token(
        db_session, await make_tenant(db_session)
    )
    device = SimulatedDevice(
        f"localhost:{gateway.port}", tmp_path / "state.json", ca_file=str(tmp_path / "ca.crt"),
        telemetry_interval_s=0.02, drop_link_every_s=0.3,
    )
    assert await device.pair(token) == str(row.id)
    with pytest.raises(PairingFailed, match="token_used"):
        await device.pair(token)
    device.fault("OVERTEMP")
    async with running(device):
        await asyncio.sleep(5)
    seqs = device.state.data["seq"]
    waiting = len(device.state.data["spool"])
    stored = 0
    for model in (Fault, DeviceEvent, TelemetrySample):
        stored += (await db_session.execute(select(func.count()).select_from(model))).scalar_one()
    # Frames in the spool may be stored but not acked yet; none is stored twice.
    assert seqs - waiting <= stored <= seqs
    assert stored > 20
    await db_session.refresh(row)
    assert (row.serial, row.board) == ("SIM-0001", "kv260")


async def test_every_command_and_config(start_gateway, db_session, tmp_path):
    signing_key = Ed25519PrivateKey.generate()
    public_key = base64.b64encode(signing_key.public_key().public_bytes_raw()).decode()
    gateway = await start_gateway(config_signing_public_key=public_key)
    row, token = await make_pending_device_with_pairing_token(
        db_session, await make_tenant(db_session)
    )
    device = SimulatedDevice(f"127.0.0.1:{gateway.port}", tmp_path / "s.json", insecure=True)
    await device.pair(token)
    async with running(device) as task:
        pushes = []
        for revision, signer in ((1, signing_key), (2, Ed25519PrivateKey.generate())):
            payload = pb.ConfigPayload(
                device_id=str(row.id), revision=revision, daemon_yaml={"telemetry": "rate: 5\n"}
            ).SerializeToString()
            push = ConfigPush(
                device_id=row.id, revision=revision, payload=payload,
                signature=signer.sign(payload),
            )
            db_session.add(push)
            await db_session.commit()
            await _until(db_session, push, lambda p: p.reported_at)
            pushes.append(push.status)
        assert pushes == [ConfigPushStatus.applied, ConfigPushStatus.rejected]

        backup_command = await _command(db_session, row, CommandKind.take_backup_now, "backup:1")
        await _until(db_session, backup_command, _answered)
        assert backup_command.status == CommandStatus.succeeded, backup_command.error
        backup = (await db_session.execute(select(Backup))).scalar_one()
        assert backup.completed_at

        device.state.data["config"] = {}
        restore = await _command(
            db_session, row, CommandKind.restore, "restore:1",
            backup_id=str(backup.id), storage_key=backup.storage_url,
        )
        await _until(db_session, restore, _answered)
        assert restore.status == CommandStatus.succeeded, restore.error
        assert device.state.data["config"] == {"telemetry": "rate: 5\n"}

        image = b"not really an image"
        assert _put(presigned_upload_url("updates/test"), image) == 200
        fields = {"artifact_id": "a", "storage_key": "updates/test", "version": "2.0.0"}
        good = await _command(
            db_session, row, CommandKind.apply_update, "update:1",
            checksum_sha256=hashlib.sha256(image).hexdigest(), **fields,
        )
        await _until(db_session, good, _answered)
        assert good.status == CommandStatus.succeeded, good.error
        assert device.state.data["version"] == "2.0.0"
        bad = await _command(
            db_session, row, CommandKind.apply_update, "update:2", checksum_sha256="00", **fields
        )
        await _until(db_session, bad, _answered)
        assert (bad.status, bad.error) == (CommandStatus.failed, "checksum does not match")
        phases = (
            await db_session.execute(
                select(DeviceUpdateProgress.phase).order_by(DeviceUpdateProgress.received_at)
            )
        ).scalars().all()
        assert phases == [
            "downloading", "installing", "rebooting", "trial", "confirmed", "downloading", "failed",
        ]

        reset = await _command(db_session, row, CommandKind.factory_reset, "reset:1")
        await _until(db_session, reset, _answered)
        await asyncio.wait_for(task, 10)  # ends by itself, unpaired
        assert "credential" not in device.state.data


async def test_revoked_device_stops(gateway, db_session, tmp_path):
    row, token = await make_pending_device_with_pairing_token(
        db_session, await make_tenant(db_session)
    )
    device = SimulatedDevice(f"127.0.0.1:{gateway.port}", tmp_path / "s.json", insecure=True)
    await device.pair(token)
    async with running(device) as task:
        await _until(db_session, row, lambda d: d.online)
        await db_session.delete(row)
        await db_session.commit()
        with pytest.raises(grpc.aio.AioRpcError) as end:
            await asyncio.wait_for(task, 10)
        assert end.value.code() == grpc.StatusCode.UNAUTHENTICATED
