import base64
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_role
from app.db.deps import get_db
from app.models.config_push import ConfigPush
from app.models.enums import PairingState, UserRole
from app.schemas.common import Page
from app.schemas.config_push import (
    ConfigDocumentOut,
    ConfigDocumentsOut,
    ConfigPushIn,
    ConfigPushListOut,
    ConfigPushOut,
    SigningKeyOut,
)
from app.services import audit, config_push, config_signing
from app.services.config_signing import SigningKeyError
from app.services.device_scope import get_tenant_device_or_404
from app.services.tenant_repo import TenantContext

router = APIRouter(prefix="/devices/{device_id}/config", tags=["config"])
signing_key_router = APIRouter(prefix="/config-signing-key", tags=["config"])


def _out(push: ConfigPush) -> ConfigPushOut:
    return ConfigPushOut(
        id=push.id,
        revision=push.revision,
        daemons=sorted(config_push.documents_of(push)),
        status=push.status,
        created_by=push.created_by,
        created_at=push.created_at,
        last_sent_at=push.last_sent_at,
        reported_at=push.reported_at,
        error=push.error,
        kept_local_paths=push.kept_local_paths,
    )


@router.get("", response_model=ConfigPushListOut)
async def list_config_pushes(
    device_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    device = await get_tenant_device_or_404(db, ctx, device_id)
    stmt = select(ConfigPush).where(ConfigPush.device_id == device.id)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await db.scalars(stmt.order_by(ConfigPush.revision.desc()).limit(limit).offset(offset))
    ).all()
    latest = await config_push.latest_push(db, device)
    return ConfigPushListOut(
        device_revision=device.config_revision,
        latest_revision=latest.revision if latest else 0,
        daemons=list(config_push.DAEMONS),
        items=[_out(r) for r in rows],
        page=Page(total=total, limit=limit, offset=offset),
    )


# Admin only, like sending one: networkd's document holds Wi-Fi and WireGuard
# secrets, and can open SSH.
@router.get("/documents", response_model=ConfigDocumentsOut)
async def get_config_documents(
    device_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    device = await get_tenant_device_or_404(db, ctx, device_id)
    latest = await config_push.latest_push(db, device)
    documents = await config_push.latest_documents(db, device)
    return ConfigDocumentsOut(
        latest_revision=latest.revision if latest else 0,
        documents={
            daemon: ConfigDocumentOut(revision=push.revision, status=push.status, yaml=text)
            for daemon, (push, text) in sorted(documents.items())
        },
    )


@router.post("", response_model=ConfigPushOut, status_code=status.HTTP_202_ACCEPTED)
async def push_config(
    device_id: UUID,
    body: ConfigPushIn,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    """Sign and queue a config revision. An offline device gets it when it
    connects; the outcome arrives as a ConfigReport."""
    device = await get_tenant_device_or_404(db, ctx, device_id)
    if device.pairing_state is not PairingState.authorized:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"device is {device.pairing_state.value}, it cannot receive config",
        )
    try:
        push = await config_push.create_push(
            db, device, ctx.user_id, body.base_revision, body.documents
        )
    except config_push.InvalidDocument as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except config_push.RevisionConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except SigningKeyError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    # Names only: the documents can hold secrets.
    await audit.record(
        db,
        ctx,
        "device.config.push",
        target_device_id=device.id,
        payload={"revision": push.revision, "daemons": sorted(body.documents)},
    )
    await db.commit()
    return _out(push)


@signing_key_router.get("", response_model=SigningKeyOut)
async def get_signing_key(ctx: TenantContext = Depends(require_role(UserRole.viewer))):
    try:
        raw = config_signing.public_key_bytes()
    except SigningKeyError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return SigningKeyOut(
        public_key=base64.b64encode(raw).decode(),
        fingerprint_sha256=config_signing.public_key_fingerprint(),
    )
