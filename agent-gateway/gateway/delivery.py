"""Sends pending_command and config_push rows to connected devices.

Each gateway replica polls Postgres for the devices it holds. A row is sent on
the device's newest stream only (device.connection_id), and is claimed with a
conditional UPDATE first, so replicas never both send it. It is sent again,
with the same command_id or revision, on a new stream or after a resend
interval, until the device answers.

The same poll ends streams whose device was deleted, whose credential no
longer counts, or that a newer stream has replaced.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, UTC

import grpc
from sqlalchemy import ARRAY, UUID, and_, bindparam, func, or_, select, update

from app.db.base import get_session_factory
from app.models.config_push import ConfigPush
from app.models.device import Device
from app.models.device_credential import DeviceCredential
from app.models.enums import CommandKind, CommandStatus, ConfigPushStatus, PairingState
from app.models.pending_command import PendingCommand
from app.services.storage import presigned_download_url
from zionhq import agent_pb2 as pb

from gateway.config import GatewaySettings
from gateway.connection_manager import Connection, ConnectionManager

logger = logging.getLogger("gateway.delivery")

# DeviceIdentity should follow the first heartbeat at once. A device that does
# not send it still gets its config, after this long.
IDENTITY_GRACE_S = 10

_OPEN_COMMAND = (CommandStatus.pending, CommandStatus.sent)
_OPEN_PUSH = (ConfigPushStatus.pending, ConfigPushStatus.sent)


def _in(column, ids):
    """column = ANY(array): one parameter, however many devices there are."""
    return column == func.any(bindparam(None, list(ids), type_=ARRAY(UUID(as_uuid=True))))


def _enqueue(connection: Connection, frame: pb.ServerFrame) -> None:
    try:
        connection.outbound.put_nowait(frame)
    except asyncio.QueueFull:
        # Filled up since we looked. The row is sent again after its interval.
        logger.warning("device %s is not reading; frame dropped", connection.device_id)


def build_command(command: PendingCommand, url_ttl_s: int) -> pb.Command:
    """Raises KeyError, TypeError or ValueError if the payload is not usable."""
    message = pb.Command(command_id=command.command_id)
    if command.expires_at is not None:
        message.expires_at_unix_ms = int(command.expires_at.timestamp() * 1000)
    payload = command.payload

    def download_url(fallback: str) -> str:
        # Signed now rather than when queued: the device may have been offline
        # for longer than a URL lasts.
        if payload.get("storage_key"):
            return presigned_download_url(payload["storage_key"], expires_in=url_ttl_s)
        return payload[fallback]

    if command.kind == CommandKind.take_backup_now:
        message.take_backup_now.SetInParent()
    elif command.kind == CommandKind.factory_reset:
        message.factory_reset.SetInParent()
    elif command.kind == CommandKind.restore:
        message.restore.backup_download_url = download_url("backup_download_url")
    elif command.kind == CommandKind.apply_update:
        message.apply_update.CopyFrom(
            pb.ApplyUpdate(
                artifact_id=payload["artifact_id"],
                artifact_download_url=download_url("artifact_download_url"),
                checksum_sha256=payload["checksum_sha256"],
                rollout_id=payload.get("rollout_id") or "",
                version=payload["version"],
                size_bytes=payload.get("size_bytes") or 0,
            )
        )
    else:
        raise ValueError(f"unknown command kind {command.kind}")
    return message


class Delivery:
    def __init__(self, connections: ConnectionManager, settings: GatewaySettings) -> None:
        self._connections = connections
        self._settings = settings

    async def run_forever(self) -> None:
        while True:
            try:
                await self.poll_once()
            except Exception:
                logger.exception("delivery poll failed")
            await asyncio.sleep(self._settings.poll_interval_s)

    async def poll_once(self) -> None:
        held = [c for c in self._connections.all() if not c.closed.done()]
        if not held:
            return
        async with get_session_factory()() as session:
            live = await self._check(session, held)
            if live:
                await self._send_commands(session, live)
                await self._send_config(session, live)

    async def _check(self, session, held: list[Connection]) -> dict[uuid.UUID, tuple]:
        """Ends streams that should not go on; returns the rest by device id,
        each with the config revision its device has."""
        devices = {
            row.id: row
            for row in await session.execute(
                select(
                    Device.id, Device.pairing_state, Device.connection_id, Device.config_revision
                ).where(_in(Device.id, [c.device_id for c in held]))
            )
        }
        credentials = set(
            (
                await session.execute(
                    select(DeviceCredential.id).where(
                        _in(DeviceCredential.id, [c.credential_id for c in held]),
                        DeviceCredential.revoked_at.is_(None),
                    )
                )
            ).scalars()
        )
        live, refused = {}, []
        for connection in held:
            device = devices.get(connection.device_id)
            if device is None:
                connection.close(grpc.StatusCode.UNAUTHENTICATED, "device was deleted")
            elif (
                device.pairing_state != PairingState.authorized
                or connection.credential_id not in credentials
            ):
                refused.append(connection)
            elif device.connection_id != connection.id:
                connection.supersede()
            else:
                live[connection.device_id] = (connection, device.config_revision)
        if refused:
            await session.execute(
                update(Device)
                .where(_in(Device.connection_id, [c.id for c in refused]))
                .values(online=False)
            )
        await session.commit()
        for connection in refused:
            connection.close(grpc.StatusCode.UNAUTHENTICATED, "credential no longer valid")
        return live

    def _due(self, connection: Connection, row, interval_s: int) -> bool:
        return (
            row.last_sent_at is None
            or row.sent_connection_id != connection.id
            or row.last_sent_at < datetime.now(UTC) - timedelta(seconds=interval_s)
        )

    async def _send_commands(self, session, live) -> None:
        now = datetime.now(UTC)
        rows = (
            await session.execute(
                select(PendingCommand)
                .where(
                    _in(PendingCommand.device_id, live),
                    PendingCommand.status.in_(_OPEN_COMMAND),
                    or_(PendingCommand.expires_at.is_(None), PendingCommand.expires_at > now),
                )
                .order_by(PendingCommand.created_at)
            )
        ).scalars().all()
        for row in rows:
            connection, _ = live[row.device_id]
            if connection.outbound.full():
                continue
            if not self._due(connection, row, self._settings.command_resend_s):
                continue
            claim = update(PendingCommand).where(
                PendingCommand.id == row.id,
                PendingCommand.status == row.status,
                PendingCommand.attempts == row.attempts,
            )
            try:
                message = build_command(row, self._settings.download_url_ttl_s)
            except (KeyError, TypeError, ValueError) as exc:
                logger.error("command %s cannot be sent: %r", row.command_id, exc)
                await session.execute(
                    claim.values(
                        status=CommandStatus.failed, error=f"HQ could not build it: {exc!r}"
                    ).execution_options(synchronize_session=False)
                )
                await session.commit()
                continue
            claimed = await session.execute(
                claim.values(
                    status=CommandStatus.sent,
                    attempts=row.attempts + 1,
                    delivered_at=func.coalesce(PendingCommand.delivered_at, now),
                    last_sent_at=now,
                    sent_connection_id=connection.id,
                ).execution_options(synchronize_session=False)
            )
            await session.commit()
            if claimed.rowcount:
                _enqueue(connection, pb.ServerFrame(command=message))

    async def _send_config(self, session, live) -> None:
        now = datetime.now(UTC)
        loop_time = asyncio.get_running_loop().time()
        ready = {
            device_id: value
            for device_id, value in live.items()
            if value[0].identified or loop_time - value[0].opened_at > IDENTITY_GRACE_S
        }
        if not ready:
            return
        revisions = (
            select(ConfigPush.device_id, func.max(ConfigPush.revision).label("revision"))
            .where(_in(ConfigPush.device_id, ready))
            .group_by(ConfigPush.device_id)
            .subquery()
        )
        newest = (
            await session.execute(
                select(
                    ConfigPush.id,
                    ConfigPush.device_id,
                    ConfigPush.revision,
                    ConfigPush.status,
                    ConfigPush.attempts,
                    ConfigPush.last_sent_at,
                    ConfigPush.sent_connection_id,
                )
                .join(
                    revisions,
                    and_(
                        ConfigPush.device_id == revisions.c.device_id,
                        ConfigPush.revision == revisions.c.revision,
                    ),
                )
            )
        ).all()
        for row in newest:
            connection, device_revision = ready[row.device_id]
            if row.status not in _OPEN_PUSH or connection.outbound.full():
                continue
            claim = update(ConfigPush).where(
                ConfigPush.id == row.id,
                ConfigPush.status == row.status,
                ConfigPush.attempts == row.attempts,
            )
            if row.revision <= device_revision:
                # If it was sent, the device's ConfigReport is on its way.
                if row.status == ConfigPushStatus.pending:
                    error = f"not newer than revision {device_revision}, which the device has"
                    logger.error("config push %s: %s", row.id, error)
                    await session.execute(
                        claim.values(status=ConfigPushStatus.rejected, error=error)
                    )
                    await session.commit()
                continue
            if not self._due(connection, row, self._settings.config_resend_s):
                continue
            sent = (
                await session.execute(
                    claim.values(
                        status=ConfigPushStatus.sent,
                        attempts=row.attempts + 1,
                        last_sent_at=now,
                        sent_connection_id=connection.id,
                    ).returning(ConfigPush.payload, ConfigPush.signature)
                )
            ).one_or_none()
            if sent:
                await session.execute(
                    update(ConfigPush)
                    .where(
                        ConfigPush.device_id == row.device_id,
                        ConfigPush.revision < row.revision,
                        ConfigPush.status.in_(_OPEN_PUSH),
                    )
                    .values(status=ConfigPushStatus.superseded)
                )
            await session.commit()
            if sent:
                push = pb.ConfigPush(payload=sent.payload, signature=sent.signature)
                _enqueue(connection, pb.ServerFrame(config_push=push))


async def expire_commands() -> int:
    async with get_session_factory()() as session:
        result = await session.execute(
            update(PendingCommand)
            .where(
                PendingCommand.status.in_(_OPEN_COMMAND),
                PendingCommand.expires_at <= datetime.now(UTC),
            )
            .values(status=CommandStatus.expired)
        )
        await session.commit()
        return result.rowcount or 0
