import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_role
from app.db.deps import get_db
from app.models.backup import Backup
from app.models.enums import CommandKind, UserRole
from app.schemas.backup import BackupListOut, BackupOut
from app.schemas.command import CommandQueuedOut, ConfirmDevice
from app.schemas.common import Page
from app.services import audit, object_store
from app.services.commands import queue_command, require_confirmation
from app.services.device_scope import get_tenant_device_or_404
from app.services.tenant_repo import TenantContext

router = APIRouter(prefix="/devices/{device_id}/backups", tags=["backups"])


@router.get("", response_model=BackupListOut)
async def list_backups(
    device_id: UUID,
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    await get_tenant_device_or_404(db, ctx, device_id)

    stmt = select(Backup).where(Backup.device_id == device_id)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    stmt = stmt.order_by(Backup.created_at.desc()).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).scalars().all()

    return BackupListOut(
        items=[BackupOut.model_validate(r) for r in rows],
        page=Page(total=total, limit=limit, offset=offset),
    )


@router.post("", response_model=CommandQueuedOut, status_code=status.HTTP_202_ACCEPTED)
async def take_backup_now(
    device_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.operator)),
):
    """Queues a TakeBackupNow command; agent-gateway delivers it
    (cross-process handoff, see PendingCommand) and the actual `backup` row
    is created when the device later uploads the blob via a LogUploadRequest(kind=BACKUP) frame.
    """
    device = await get_tenant_device_or_404(db, ctx, device_id)
    command_id = queue_command(db, device, CommandKind.take_backup_now)
    await audit.record(db, ctx, "device.backup.request", target_device_id=device_id)
    await db.commit()
    return CommandQueuedOut(command_id=command_id)


@router.post(
    "/{backup_id}/restore",
    response_model=CommandQueuedOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def restore_backup(
    device_id: UUID,
    backup_id: UUID,
    body: ConfirmDevice,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    device = await get_tenant_device_or_404(db, ctx, device_id)
    require_confirmation(device, body)
    stmt = select(Backup).where(Backup.id == backup_id, Backup.device_id == device_id)
    backup = (await db.execute(stmt)).scalar_one_or_none()
    if backup is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "backup not found")

    # The row is made when the device asks for an upload URL.
    if await asyncio.to_thread(object_store.size, backup.storage_url) is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "the device never finished uploading this backup"
        )

    command_id = queue_command(
        db,
        device,
        CommandKind.restore,
        ref=str(backup_id),
        payload={
            "backup_id": str(backup_id),
            "storage_key": backup.storage_url,
        },
    )
    # Written before the command is even delivered, let alone applied --
    # there must be a record even if the device never acknowledges
    # (ARCHITECTURE.md §6).
    await audit.record(
        db,
        ctx,
        "device.restore.request",
        target_device_id=device_id,
        payload={"backup_id": str(backup_id)},
    )
    await db.commit()
    return CommandQueuedOut(command_id=command_id)
