"""Moves rollouts forward: sends ApplyUpdate to the devices of the current
stage, watches the outcomes agent-gateway records, opens the next stage, and
halts after too many failures.

State lives in Postgres only. Each step is one transaction that holds the
rollout's row lock, so any number of API replicas can run this.
"""

import logging
from datetime import datetime, timedelta, UTC
from uuid import UUID

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_session_factory
from app.models.device import Device
from app.models.enums import (
    CommandKind,
    CommandStatus,
    DeviceRolloutStatus,
    PairingState,
    RolloutStatus,
)
from app.models.pending_command import PendingCommand
from app.models.update import UpdateArtifact, UpdateRollout, UpdateRolloutDevice
from app.services.commands import queue_command
from app.services.rollouts import ALREADY_INSTALLED, proven, recall_undelivered

logger = logging.getLogger("workers.rollouts")

_Status = DeviceRolloutStatus


def _only_acked(row):
    """Marked succeeded by a CommandAck. That says the device took the
    command; only the CONFIRMED phase says the new version works."""
    return and_(
        row.status == _Status.succeeded, row.phase.is_distinct_from("confirmed")
    )


async def advance_all() -> None:
    async with get_session_factory()() as session:
        ids = (
            await session.scalars(
                select(UpdateRollout.id).where(
                    or_(
                        UpdateRollout.status == RolloutStatus.in_progress,
                        # Paused, halted or cancelled, but devices are still at it.
                        exists().where(
                            UpdateRolloutDevice.rollout_id == UpdateRollout.id,
                            or_(
                                UpdateRolloutDevice.status == _Status.applying,
                                _only_acked(UpdateRolloutDevice),
                            ),
                        ),
                    )
                )
            )
        ).all()
    for rollout_id in ids:
        try:
            await advance(rollout_id)
        except Exception:
            logger.exception("rollout %s", rollout_id)


async def advance(rollout_id: UUID) -> None:
    async with get_session_factory()() as session:
        rollout = await session.scalar(
            select(UpdateRollout)
            .where(UpdateRollout.id == rollout_id)
            .with_for_update(skip_locked=True)
        )
        if rollout is None:
            return  # another replica has it
        rows = (
            await session.scalars(
                select(UpdateRolloutDevice)
                .where(UpdateRolloutDevice.rollout_id == rollout_id)
                .with_for_update(skip_locked=True)
            )
        ).all()
        total = await session.scalar(
            select(func.count())
            .select_from(UpdateRolloutDevice)
            .where(UpdateRolloutDevice.rollout_id == rollout_id)
        )
        if len(rows) != total:
            return  # the gateway is writing one; look again next time

        await _settle(session, rollout, rows)
        if rollout.status is RolloutStatus.in_progress:
            await _run_stages(session, rollout, rows)
        await session.commit()


async def _settle(session: AsyncSession, rollout: UpdateRollout, rows) -> None:
    """Outcomes that agent-gateway does not write itself: refused commands,
    timeouts, and commands that never left HQ."""
    for row in rows:
        if row.status is _Status.succeeded and row.phase != "confirmed":
            row.status, row.applied_at = _Status.applying, None
            if rollout.status is RolloutStatus.completed:
                rollout.status, rollout.completed_at = RolloutStatus.in_progress, None
    applying = [r for r in rows if r.status is _Status.applying]
    # Read without a lock: the gateway holds a command while it writes the
    # device row, which is locked here.
    commands = {
        c.command_id: c
        for c in await session.scalars(
            select(PendingCommand)
            .where(PendingCommand.command_id.in_([r.command_id for r in applying]))
            .execution_options(populate_existing=True)
        )
    }
    now = datetime.now(UTC)
    timeout = timedelta(minutes=rollout.device_timeout_min)
    for row in applying:
        command = commands.get(row.command_id)
        if command is None:
            _fail(row, now, "the update command no longer exists")
        elif command.status is CommandStatus.failed:
            _fail(row, now, command.error or "the device refused the update")
        elif now < row.dispatched_at + timeout:
            continue
        elif command.attempts == 0:
            # It went offline before the command was sent. Not a failure.
            if command.status is CommandStatus.pending and not await _expire(session, command):
                continue  # sent just now after all
            row.command_id = row.dispatched_at = None
            row.status = (
                _Status.cancelled
                if rollout.status is RolloutStatus.cancelled
                else _Status.pending
            )
        else:
            phase = f", last phase {row.phase}" if row.phase else ""
            _fail(row, now, f"not confirmed within {rollout.device_timeout_min} minutes{phase}")


async def _expire(session: AsyncSession, command: PendingCommand) -> bool:
    result = await session.execute(
        update(PendingCommand)
        .where(
            PendingCommand.id == command.id,
            PendingCommand.status == CommandStatus.pending,
            PendingCommand.attempts == 0,
        )
        .values(status=CommandStatus.expired)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def _fail(row: UpdateRolloutDevice, now: datetime, error: str) -> None:
    row.status = _Status.failed
    row.error = error
    row.applied_at = now


async def _halt(session: AsyncSession, rollout: UpdateRollout, reason: str) -> None:
    logger.warning("rollout %s halted: %s", rollout.id, reason)
    rollout.status = RolloutStatus.halted
    rollout.halt_reason = reason
    await session.flush()
    await recall_undelivered(session, rollout, _Status.pending)


async def _run_stages(session: AsyncSession, rollout: UpdateRollout, rows) -> None:
    failed = sum(r.status is _Status.failed for r in rows)
    if failed - rollout.accepted_failures >= rollout.max_failures:
        await _halt(session, rollout, f"{failed} of {len(rows)} devices failed")
        return

    artifact = await session.get_one(UpdateArtifact, rollout.artifact_id)
    while True:
        # Earlier stages too: a device that was offline is caught up on.
        waiting = [
            r
            for r in rows
            if r.stage <= rollout.current_stage and r.status is _Status.pending
        ]
        busy = await _dispatch(session, rollout, artifact, waiting)
        opened = [r for r in rows if r.stage <= rollout.current_stage]
        if busy or any(r.status is _Status.applying for r in opened):
            return

        stage = [r for r in opened if r.stage == rollout.current_stage]
        if any(r.status is _Status.pending for r in stage) and not any(map(proven, stage)):
            return  # everyone else here is offline: nothing learnt from this stage yet
        last = rollout.current_stage == len(rollout.stages) - 1
        if stage and not any(map(proven, opened)):
            reason = "no device has confirmed the update"
            if last:
                rollout.status = RolloutStatus.failed
                rollout.halt_reason = reason
                rollout.completed_at = datetime.now(UTC)
            else:
                await _halt(session, rollout, reason)
            return
        if not last:
            rollout.current_stage += 1
            continue
        if not any(r.status is _Status.pending for r in rows):
            rollout.status = RolloutStatus.completed
            rollout.completed_at = datetime.now(UTC)
        return


async def _dispatch(
    session: AsyncSession, rollout: UpdateRollout, artifact: UpdateArtifact, waiting
) -> bool:
    """Send to every waiting device that can take it now. True if an online
    device has to wait, so the stage is not over."""
    if not waiting:
        return False
    # Locked so that two rollouts cannot both pick a device; skipped if the
    # gateway is writing it.
    devices = {
        d.id: d
        for d in await session.scalars(
            select(Device)
            .where(Device.id.in_([r.device_id for r in waiting]))
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
    }
    updating = set(
        await session.scalars(
            select(UpdateRolloutDevice.device_id).where(
                UpdateRolloutDevice.device_id.in_(devices),
                UpdateRolloutDevice.status == _Status.applying,
            )
        )
    )
    now = datetime.now(UTC)
    offline_deadline = rollout.started_at + timedelta(hours=rollout.offline_timeout_h)
    busy = False
    for row in waiting:
        device = devices.get(row.device_id)
        if device is None or device.id in updating:
            busy = True
        elif device.pairing_state is not PairingState.authorized:
            row.status, row.error = _Status.skipped, f"device is {device.pairing_state.value}"
        elif device.os_version == artifact.version:
            row.status, row.error = _Status.skipped, ALREADY_INSTALLED
            row.running_version = device.os_version
        elif device.online:
            row.status = _Status.applying
            row.dispatched_at = now
            row.command_id = queue_command(
                session,
                device,
                CommandKind.apply_update,
                ref=str(rollout.id),
                payload={
                    "artifact_id": str(artifact.id),
                    "storage_key": artifact.storage_url,
                    "checksum_sha256": artifact.checksum_sha256,
                    "rollout_id": str(rollout.id),
                    "version": artifact.version,
                    "size_bytes": artifact.size_bytes,
                },
                valid_for=timedelta(minutes=rollout.device_timeout_min),
            )
        elif now >= offline_deadline:
            row.status = _Status.skipped
            row.error = f"offline for {rollout.offline_timeout_h} hours"
    await session.flush()
    return busy
