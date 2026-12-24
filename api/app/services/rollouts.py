"""What operators do to a rollout. The worker in app/workers/rollouts.py does
the rest. Everything that changes a rollout holds a lock on its row, so API
requests and the workers of all replicas take turns.

Lock order: agent-gateway locks an update_rollout_device row and then the
rollout. Code that holds the rollout must therefore never wait for a device
row the gateway may be writing, only skip it.
"""

import hashlib
import math
from datetime import datetime, UTC
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.device import Device
from app.models.enums import (
    ArtifactState,
    CommandStatus,
    DeviceRolloutStatus,
    PairingState,
    RolloutStatus,
    RolloutTarget,
)
from app.models.pending_command import PendingCommand
from app.models.update import UpdateArtifact, UpdateRollout, UpdateRolloutDevice
from app.schemas.rollout import RolloutCreate, Stage
from app.services.tenant_repo import TenantContext, TenantRepo


ALREADY_INSTALLED = "already runs this version"


class RolloutError(Exception):
    pass


def proven(row: UpdateRolloutDevice) -> bool:
    """This version is known to work on the device."""
    return row.status is DeviceRolloutStatus.succeeded or (
        row.status is DeviceRolloutStatus.skipped and row.error == ALREADY_INSTALLED
    )


def assign_stages(
    rollout_id: UUID, devices: list[tuple[UUID, str | None]], stages: list[Stage]
) -> dict[UUID, int]:
    """Stage index of each (device id, group). Within a percentage stage the
    order is arbitrary but fixed per rollout, so that the same few devices do
    not go first every time."""
    order = sorted(
        devices, key=lambda d: hashlib.sha256(rollout_id.bytes + d[0].bytes).digest()
    )
    assigned: dict[UUID, int] = {}
    for index, stage in enumerate(stages):
        left = [d for d in order if d[0] not in assigned]
        if stage.group is not None:
            chosen = [d for d in left if d[1] == stage.group]
        else:
            goal = math.ceil(len(devices) * stage.percent / 100)
            chosen = left[: max(0, goal - len(assigned))]
        assigned.update((d[0], index) for d in chosen)
    return assigned


async def create(db: AsyncSession, ctx: TenantContext, body: RolloutCreate) -> UpdateRollout:
    # Shared lock: the artifact must not be deleted meanwhile.
    artifact = (
        await db.execute(
            TenantRepo(db, ctx)
            .scoped(UpdateArtifact)
            .where(UpdateArtifact.id == body.artifact_id)
            .with_for_update(read=True)
        )
    ).scalar_one_or_none()
    if artifact is None:
        raise RolloutError("artifact not found")
    if artifact.state is not ArtifactState.ready:
        raise RolloutError(f"the artifact is {artifact.state.value}, not ready")

    query = select(Device.id, Device.fleet_group).where(
        Device.tenant_id == ctx.tenant_id,
        Device.pairing_state == PairingState.authorized,
        Device.board == artifact.target_board_rev,
    )
    selector: dict = {}
    if body.target is RolloutTarget.device_group:
        selector = {"group": body.group}
        query = query.where(Device.fleet_group == body.group)
    elif body.target is RolloutTarget.specific_devices:
        wanted = sorted(set(body.device_ids))
        selector = {"device_ids": [str(i) for i in wanted]}
        query = query.where(Device.id.in_(wanted))
    devices = [(row.id, row.fleet_group) for row in await db.execute(query)]
    if body.target is RolloutTarget.specific_devices and len(devices) != len(wanted):
        raise RolloutError(
            f"{len(wanted) - len(devices)} of the devices are not paired "
            f"{artifact.target_board_rev} devices"
        )
    if not devices:
        raise RolloutError(f"no paired {artifact.target_board_rev} device matches")

    rollout = UpdateRollout(
        id=uuid4(),
        artifact_id=artifact.id,
        target=body.target,
        target_selector=selector,
        stages=[s.model_dump(exclude_none=True) for s in body.stages],
        max_failures=body.max_failures,
        device_timeout_min=body.device_timeout_min,
        offline_timeout_h=body.offline_timeout_h,
        created_by=ctx.user_id,
    )
    db.add(rollout)
    await db.flush()
    for device_id, stage in assign_stages(rollout.id, devices, body.stages).items():
        db.add(UpdateRolloutDevice(rollout_id=rollout.id, device_id=device_id, stage=stage))
    await db.flush()
    return rollout


async def get_locked(db: AsyncSession, ctx: TenantContext, rollout_id: UUID) -> UpdateRollout:
    rollout = (
        await db.execute(
            select(UpdateRollout)
            .join(UpdateArtifact)
            .where(UpdateRollout.id == rollout_id, UpdateArtifact.tenant_id == ctx.tenant_id)
            .with_for_update(of=UpdateRollout)
        )
    ).scalar_one_or_none()
    if rollout is None:
        raise RolloutError("rollout not found")
    return rollout


def _require(rollout: UpdateRollout, *allowed: RolloutStatus) -> None:
    if rollout.status not in allowed:
        raise RolloutError(f"the rollout is {rollout.status.value}")


async def start(db: AsyncSession, rollout: UpdateRollout) -> None:
    _require(rollout, RolloutStatus.pending)
    rollout.status = RolloutStatus.in_progress
    rollout.started_at = datetime.now(UTC)


async def pause(db: AsyncSession, rollout: UpdateRollout) -> None:
    _require(rollout, RolloutStatus.in_progress)
    rollout.status = RolloutStatus.paused
    await recall_undelivered(db, rollout, DeviceRolloutStatus.pending)


async def resume(db: AsyncSession, rollout: UpdateRollout) -> None:
    """Also after a halt: the failures so far are then accepted, and it takes
    max_failures more to halt again."""
    _require(rollout, RolloutStatus.paused, RolloutStatus.halted)
    if rollout.status is RolloutStatus.halted:
        rows = (
            await db.scalars(
                select(UpdateRolloutDevice).where(UpdateRolloutDevice.rollout_id == rollout.id)
            )
        ).all()
        rollout.accepted_failures = sum(r.status is DeviceRolloutStatus.failed for r in rows)
        rollout.halt_reason = None
        opened = [r for r in rows if r.stage <= rollout.current_stage]
        unfinished = (DeviceRolloutStatus.pending, DeviceRolloutStatus.applying)
        if not any(proven(r) or r.status in unfinished for r in opened) and (
            rollout.current_stage < len(rollout.stages) - 1
        ):
            # Nobody is left in this stage to prove the update. Going on
            # regardless is what the operator just asked for.
            rollout.current_stage += 1
    rollout.status = RolloutStatus.in_progress


async def cancel(db: AsyncSession, rollout: UpdateRollout) -> None:
    """Devices that already have the command carry on; HQ cannot stop them."""
    _require(
        rollout,
        RolloutStatus.pending,
        RolloutStatus.in_progress,
        RolloutStatus.paused,
        RolloutStatus.halted,
    )
    rollout.status = RolloutStatus.cancelled
    rollout.completed_at = datetime.now(UTC)
    await recall_undelivered(db, rollout, DeviceRolloutStatus.cancelled)
    await db.execute(
        update(UpdateRolloutDevice)
        .where(
            UpdateRolloutDevice.rollout_id == rollout.id,
            UpdateRolloutDevice.status == DeviceRolloutStatus.pending,
        )
        .values(status=DeviceRolloutStatus.cancelled)
    )


async def recall_undelivered(
    db: AsyncSession, rollout: UpdateRollout, status: DeviceRolloutStatus
) -> None:
    """Cancel the commands agent-gateway has not sent. Its claim and this
    update both test the command's status, so exactly one of them wins; the
    device rows are free, because the gateway writes one only after sending."""
    recalled = (
        await db.scalars(
            update(PendingCommand)
            .where(
                PendingCommand.command_id.in_(
                    select(UpdateRolloutDevice.command_id).where(
                        UpdateRolloutDevice.rollout_id == rollout.id,
                        UpdateRolloutDevice.status == DeviceRolloutStatus.applying,
                    )
                ),
                PendingCommand.status == CommandStatus.pending,
                PendingCommand.attempts == 0,
            )
            .values(status=CommandStatus.cancelled)
            .returning(PendingCommand.command_id)
            .execution_options(synchronize_session=False)
        )
    ).all()
    if recalled:
        await db.execute(
            update(UpdateRolloutDevice)
            .where(
                UpdateRolloutDevice.rollout_id == rollout.id,
                UpdateRolloutDevice.command_id.in_(recalled),
            )
            .values(status=status, command_id=None, dispatched_at=None)
        )
