"""What a device has told HQ about itself, and what HQ has told it to do."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_role
from app.db.deps import get_db
from app.models.device_report import DeviceEvent, DeviceHealth, ReportedAlarm
from app.models.enums import CommandKind, CommandStatus, UserRole
from app.models.pending_command import PendingCommand
from app.schemas.common import Page
from app.schemas.device_report import (
    CommandListOut,
    CommandOut,
    DeviceEventListOut,
    DeviceHealthListOut,
    ReportedAlarmListOut,
)
from app.services import audit
from app.services.device_scope import get_tenant_device_or_404
from app.services.tenant_repo import TenantContext

router = APIRouter(prefix="/devices/{device_id}", tags=["devices"])


async def _page(db: AsyncSession, stmt, order, limit: int, offset: int) -> dict:
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await db.scalars(stmt.order_by(*order).limit(limit).offset(offset))
    return {"items": rows.all(), "page": Page(total=total, limit=limit, offset=offset)}


@router.get("/events", response_model=DeviceEventListOut)
async def list_events(
    device_id: UUID,
    kind: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    await get_tenant_device_or_404(db, ctx, device_id)
    stmt = select(DeviceEvent).where(DeviceEvent.device_id == device_id)
    if kind:
        stmt = stmt.where(DeviceEvent.kind == kind)
    order = (DeviceEvent.at.desc(), DeviceEvent.id)
    return await _page(db, stmt, order, limit, offset)


@router.get("/health", response_model=DeviceHealthListOut)
async def list_health(
    device_id: UUID,
    limit: int = Query(default=1, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    await get_tenant_device_or_404(db, ctx, device_id)
    stmt = select(DeviceHealth).where(DeviceHealth.device_id == device_id)
    order = (DeviceHealth.at.desc(), DeviceHealth.id)
    return await _page(db, stmt, order, limit, offset)


@router.get("/reported-alarms", response_model=ReportedAlarmListOut)
async def list_reported_alarms(
    device_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    """Open alarms first. Only the device can clear one."""
    await get_tenant_device_or_404(db, ctx, device_id)
    stmt = select(ReportedAlarm).where(ReportedAlarm.device_id == device_id)
    order = (
        ReportedAlarm.resolved_at.is_not(None),
        ReportedAlarm.triggered_at.desc(),
        ReportedAlarm.id,
    )
    return await _page(db, stmt, order, limit, offset)


@router.get("/commands", response_model=CommandListOut)
async def list_commands(
    device_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    await get_tenant_device_or_404(db, ctx, device_id)
    stmt = select(PendingCommand).where(PendingCommand.device_id == device_id)
    order = (PendingCommand.created_at.desc(), PendingCommand.id)
    return await _page(db, stmt, order, limit, offset)


@router.post("/commands/{command_id}/cancel", response_model=CommandOut)
async def cancel_command(
    device_id: UUID,
    command_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.operator)),
):
    """Only before it is sent: a device cannot be told to stop."""
    await get_tenant_device_or_404(db, ctx, device_id)
    stmt = select(PendingCommand).where(
        PendingCommand.device_id == device_id, PendingCommand.command_id == command_id
    )
    command = (await db.scalars(stmt)).one_or_none()
    if command is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "command not found")
    if command.kind is CommandKind.apply_update:
        raise HTTPException(status.HTTP_409_CONFLICT, "pause or cancel the rollout instead")
    # Conditional, because agent-gateway may be claiming it right now.
    cancelled = await db.execute(
        update(PendingCommand)
        .where(
            PendingCommand.id == command.id,
            PendingCommand.status == CommandStatus.pending,
            PendingCommand.attempts == 0,
        )
        .values(status=CommandStatus.cancelled)
        .execution_options(synchronize_session=False)
    )
    if not cancelled.rowcount:
        raise HTTPException(status.HTTP_409_CONFLICT, "the command was already sent or is over")
    await audit.record(
        db,
        ctx,
        "device.command.cancel",
        target_device_id=device_id,
        payload={"command_id": command_id},
    )
    await db.commit()
    await db.refresh(command)
    return command
