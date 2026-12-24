from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_role
from app.db.deps import get_db
from app.models.device import Device
from app.models.enums import UserRole
from app.models.update import UpdateArtifact, UpdateRollout, UpdateRolloutDevice
from app.schemas.common import Page
from app.schemas.rollout import (
    RolloutCreate,
    RolloutDeviceListOut,
    RolloutDeviceOut,
    RolloutListOut,
    RolloutOut,
)
from app.services import audit, rollouts
from app.services.rollouts import RolloutError
from app.services.tenant_repo import TenantContext

router = APIRouter(prefix="/rollouts", tags=["updates"])


def _scoped(ctx: TenantContext) -> Select:
    return (
        select(UpdateRollout, UpdateArtifact)
        .join(UpdateArtifact, UpdateRollout.artifact_id == UpdateArtifact.id)
        .where(UpdateArtifact.tenant_id == ctx.tenant_id)
    )


async def _out(db: AsyncSession, pairs) -> list[RolloutOut]:
    pairs = list(pairs)
    counts: dict[UUID, dict] = {rollout.id: {} for rollout, _ in pairs}
    for rollout_id, state, count in await db.execute(
        select(UpdateRolloutDevice.rollout_id, UpdateRolloutDevice.status, func.count())
        .where(UpdateRolloutDevice.rollout_id.in_(counts))
        .group_by(UpdateRolloutDevice.rollout_id, UpdateRolloutDevice.status)
    ):
        counts[rollout_id][state] = count
    return [
        RolloutOut(
            id=r.id,
            artifact_id=a.id,
            version=a.version,
            board=a.target_board_rev,
            target=r.target,
            target_selector=r.target_selector,
            status=r.status,
            halt_reason=r.halt_reason,
            stages=r.stages,
            current_stage=r.current_stage,
            max_failures=r.max_failures,
            device_timeout_min=r.device_timeout_min,
            offline_timeout_h=r.offline_timeout_h,
            created_at=r.created_at,
            started_at=r.started_at,
            completed_at=r.completed_at,
            counts=counts[r.id],
        )
        for r, a in pairs
    ]


async def _one(db: AsyncSession, ctx: TenantContext, rollout_id: UUID) -> RolloutOut:
    pair = (await db.execute(_scoped(ctx).where(UpdateRollout.id == rollout_id))).one_or_none()
    if pair is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "rollout not found")
    return (await _out(db, [pair]))[0]


@router.get("", response_model=RolloutListOut)
async def list_rollouts(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    stmt = _scoped(ctx)
    total = await db.scalar(
        select(func.count()).select_from(stmt.with_only_columns(UpdateRollout.id).subquery())
    )
    pairs = await db.execute(
        stmt.order_by(UpdateRollout.created_at.desc()).limit(limit).offset(offset)
    )
    return RolloutListOut(
        items=await _out(db, pairs), page=Page(total=total, limit=limit, offset=offset)
    )


@router.get("/{rollout_id}", response_model=RolloutOut)
async def get_rollout(
    rollout_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    return await _one(db, ctx, rollout_id)


@router.get("/{rollout_id}/devices", response_model=RolloutDeviceListOut)
async def list_rollout_devices(
    rollout_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    await _one(db, ctx, rollout_id)
    stmt = (
        select(UpdateRolloutDevice, Device.name, Device.online)
        .join(Device, Device.id == UpdateRolloutDevice.device_id)
        .where(UpdateRolloutDevice.rollout_id == rollout_id)
    )
    total = await db.scalar(
        select(func.count())
        .select_from(UpdateRolloutDevice)
        .where(UpdateRolloutDevice.rollout_id == rollout_id)
    )
    rows = await db.execute(
        stmt.order_by(UpdateRolloutDevice.stage, Device.name).limit(limit).offset(offset)
    )
    return RolloutDeviceListOut(
        items=[
            RolloutDeviceOut(
                device_id=row.device_id,
                device_name=name,
                online=online,
                stage=row.stage,
                status=row.status,
                phase=row.phase,
                percent=row.percent,
                detail=row.detail,
                error=row.error,
                running_version=row.running_version,
                dispatched_at=row.dispatched_at,
                progress_at=row.progress_at,
            )
            for row, name, online in rows
        ],
        page=Page(total=total, limit=limit, offset=offset),
    )


@router.post("", response_model=RolloutOut, status_code=status.HTTP_201_CREATED)
async def create_rollout(
    body: RolloutCreate,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    """Fixes the target devices and their stages. Nothing is sent before
    `start`."""
    try:
        rollout = await rollouts.create(db, ctx, body)
    except RolloutError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await audit.record(
        db, ctx, "rollout.create", payload={"rollout_id": str(rollout.id), **body.model_dump(
            mode="json", exclude={"device_ids"}, exclude_none=True)},
    )
    await db.commit()
    return await _one(db, ctx, rollout.id)


async def _act(db: AsyncSession, ctx: TenantContext, rollout_id: UUID, action) -> RolloutOut:
    await _one(db, ctx, rollout_id)
    try:
        rollout = await rollouts.get_locked(db, ctx, rollout_id)
        before = rollout.status.value
        await action(db, rollout)
    except RolloutError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await audit.record(
        db,
        ctx,
        f"rollout.{action.__name__}",
        payload={"rollout_id": str(rollout_id), "from": before},
    )
    await db.commit()
    return await _one(db, ctx, rollout_id)


@router.post("/{rollout_id}/start", response_model=RolloutOut)
async def start_rollout(
    rollout_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    return await _act(db, ctx, rollout_id, rollouts.start)


# Operators may stop a bad update; only admins may send one.
@router.post("/{rollout_id}/pause", response_model=RolloutOut)
async def pause_rollout(
    rollout_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.operator)),
):
    return await _act(db, ctx, rollout_id, rollouts.pause)


@router.post("/{rollout_id}/resume", response_model=RolloutOut)
async def resume_rollout(
    rollout_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    return await _act(db, ctx, rollout_id, rollouts.resume)


@router.post("/{rollout_id}/cancel", response_model=RolloutOut)
async def cancel_rollout(
    rollout_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    return await _act(db, ctx, rollout_id, rollouts.cancel)
