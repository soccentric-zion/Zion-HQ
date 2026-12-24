"""Commands and config reach the device, and are repeated until answered (G22)."""

import asyncio
import http.client
import time
import urllib.request
from datetime import datetime, timedelta, UTC
from urllib.parse import urlsplit

import grpc
from sqlalchemy import select, update

from app.models.backup import Backup
from app.models.config_push import ConfigPush
from app.models.enums import CommandKind, CommandStatus, ConfigPushStatus
from app.models.pending_command import PendingCommand
from gateway.delivery import expire_commands
from tests.link import Link, now_ms
from zionhq import agent_pb2 as pb

BACKUP = CommandKind.take_backup_now


def _put(url: str, body: bytes) -> int:
    """PUT without a Content-Type, as the device does; urllib would add one."""
    parts = urlsplit(url)
    connection = http.client.HTTPConnection(parts.netloc, timeout=10)
    connection.request("PUT", f"{parts.path}?{parts.query}", body)
    return connection.getresponse().status


async def _queue(session, device, command_id="backup:1", kind=BACKUP, **kw) -> PendingCommand:
    row = PendingCommand(device_id=device.id, command_id=command_id, kind=kind, **kw)
    session.add(row)
    await session.commit()
    return row


async def _push(session, device, revision, **kw) -> ConfigPush:
    row = ConfigPush(
        device_id=device.id, revision=revision, payload=b"p%d" % revision, signature=b"sig", **kw
    )
    session.add(row)
    await session.commit()
    return row


async def test_command_is_delivered_on_connect_and_when_created(gateway, device, db_session):
    first = await _queue(db_session, device, "backup:1")
    async with Link(gateway.port, device.id, device.credential) as link:
        assert (await link.recv()).command.command_id == "backup:1"

        started = time.monotonic()
        expires = datetime.now(UTC) + timedelta(hours=1)
        await _queue(db_session, device, "reset", CommandKind.factory_reset, expires_at=expires)
        command = (await link.recv()).command
        assert time.monotonic() - started < 2
        assert command.WhichOneof("kind") == "factory_reset"
        assert command.expires_at_unix_ms == int(expires.timestamp() * 1000)

        ack = pb.CommandAck(command_id="backup:1", success=True)
        await link.store(1, command_ack=ack)
        await link.store(2, command_ack=pb.CommandAck(command_id="reset", error="busy"))
        await link.store(3, command_ack=pb.CommandAck(command_id="reset", success=True))
    await db_session.refresh(first)
    assert first.status == CommandStatus.succeeded and first.delivered_at and first.acked_at
    second = (
        await db_session.execute(select(PendingCommand).where(PendingCommand.command_id == "reset"))
    ).scalar_one()
    assert (second.status, second.error) == (CommandStatus.failed, "busy")  # first answer counts


async def test_unanswered_command_is_repeated_with_the_same_id(start_gateway, device, db_session):
    gateway = await start_gateway(command_resend_s=1)
    row = await _queue(db_session, device)
    async with Link(gateway.port, device.id, device.credential) as link:
        assert (await link.recv()).command.command_id == "backup:1"
        assert (await link.recv()).command.command_id == "backup:1"  # after the interval
    async with Link(gateway.port, device.id, device.credential) as link:
        assert (await link.recv(0.8)).command.command_id == "backup:1"  # at once on reconnect
        await link.store(1, command_ack=pb.CommandAck(command_id="backup:1", success=True))
        assert await link.silent(1.5)
    await db_session.refresh(row)
    assert row.attempts == 3


async def test_only_the_newest_stream_among_replicas_gets_commands(
    start_gateway, device, db_session
):
    one, two = await start_gateway(), await start_gateway()
    async with Link(one.port, device.id, device.credential) as old:
        async with Link(two.port, device.id, device.credential) as new:
            assert await old.ended() == grpc.StatusCode.ABORTED
            row = await _queue(db_session, device)
            assert (await new.recv()).command.command_id == "backup:1"
            assert await new.silent()
    await db_session.refresh(row)
    assert row.attempts == 1


async def test_expired_or_foreign_commands_are_not_delivered(gateway, device, db_session):
    past = datetime.now(UTC) - timedelta(seconds=1)
    row = await _queue(db_session, device, expires_at=past)
    assert await expire_commands() == 1
    await db_session.refresh(row)
    assert row.status == CommandStatus.expired
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(1, command_ack=pb.CommandAck(command_id="someone-else", success=True))
        assert await link.silent()


async def test_command_that_cannot_be_built_fails_visibly(gateway, device, db_session):
    bad = await _queue(db_session, device, "update:1", CommandKind.apply_update, payload={})
    await _queue(db_session, device, "backup:1")
    async with Link(gateway.port, device.id, device.credential) as link:
        assert (await link.recv()).command.command_id == "backup:1"
    await db_session.refresh(bad)
    assert bad.status == CommandStatus.failed and "artifact_id" in bad.error


async def test_backup_then_restore_through_storage(gateway, device, db_session):
    await _queue(db_session, device, "backup:1")
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.recv()
        request = pb.LogUploadRequest(
            kind=pb.LogUploadRequest.BACKUP, size_bytes_estimate=3 * 2**30, request_ref="r-1",
            command_id="backup:1",
        )
        await link.send(1, log_upload_request=request)
        first, acked = (await link.recv()).signed_upload_url, await link.recv()
        assert first.request_ref == "r-1" and first.expires_at_unix_ms > now_ms()
        assert acked.frame_ack.up_to_seq == 1
        # The answer was lost: the same request gets a URL for the same object.
        await link.send(1, log_upload_request=request)
        again = (await link.recv()).signed_upload_url
        assert again.upload_url.split("?")[0] == first.upload_url.split("?")[0]
        await link.recv()

        assert await asyncio.to_thread(_put, again.upload_url, b"backup-bytes") == 200
        backup = (await db_session.execute(select(Backup))).scalar_one()
        assert (backup.command_id, backup.completed_at) == ("backup:1", None)
        await link.store(2, command_ack=pb.CommandAck(command_id="backup:1", success=True))
        await db_session.refresh(backup)
        assert backup.completed_at

        await _queue(
            db_session, device, f"restore:{backup.id}:x", CommandKind.restore,
            payload={"backup_id": str(backup.id), "storage_key": backup.storage_url,
                     "backup_download_url": "http://expired.invalid/"},
        )
        command = (await link.recv()).command
        body = await asyncio.to_thread(
            lambda: urllib.request.urlopen(command.restore.backup_download_url).read()
        )
        assert body == b"backup-bytes"
        await link.store(
            3, command_ack=pb.CommandAck(command_id=command.command_id, success=True)
        )
    await db_session.refresh(backup)
    assert backup.restored_at


async def test_upload_for_another_devices_command_is_not_linked(gateway, device, db_session):
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.send(
            log_upload_request=pb.LogUploadRequest(
                kind=pb.LogUploadRequest.BACKUP, command_id="backup:other"
            )
        )
        assert (await link.recv()).signed_upload_url.request_ref
    assert (await db_session.execute(select(Backup))).scalar_one().command_id is None


async def test_newest_config_is_sent_unchanged_after_identity(gateway, device, db_session):
    old, new = await _push(db_session, device, 5), await _push(db_session, device, 6)
    async with Link(gateway.port, device.id, device.credential) as link:
        await asyncio.sleep(0.3)
        await link.store(1, identity=pb.DeviceIdentity(config_revision=2))
        assert (await link.recv()).config_push == pb.ConfigPush(payload=b"p6", signature=b"sig")
        await db_session.refresh(old)
        await db_session.refresh(new)
        assert old.status == ConfigPushStatus.superseded
        assert (new.status, new.attempts) == (ConfigPushStatus.sent, 1)
        await link.store(
            2, config_report=pb.ConfigReport(revision=6, result=pb.ConfigReport.APPLIED)
        )
        await _push(db_session, device, 7)
        assert (await link.recv()).config_push.payload == b"p7"
    # Applied, but the report is still in the device's spool: not sent again.
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(3, identity=pb.DeviceIdentity(config_revision=7))
        assert await link.silent()


async def test_config_not_newer_than_the_device_is_refused(gateway, device, db_session):
    row = await _push(db_session, device, 3)
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.store(1, identity=pb.DeviceIdentity(config_revision=9))
        assert await link.silent()
    await db_session.refresh(row)
    assert row.status == ConfigPushStatus.rejected and "revision 9" in row.error


async def test_resend_uses_the_stored_time(start_gateway, device, db_session):
    gateway = await start_gateway(command_resend_s=3600)
    await _queue(db_session, device)
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.recv()
        await db_session.execute(
            update(PendingCommand).values(last_sent_at=datetime.now(UTC) - timedelta(hours=2))
        )
        await db_session.commit()
        assert (await link.recv()).command.command_id == "backup:1"
