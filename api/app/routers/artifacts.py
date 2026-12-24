import asyncio
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_role
from app.db.deps import get_db
from app.models.enums import ArtifactState, UserRole
from app.models.update import UpdateArtifact, UpdateRollout
from app.schemas.artifact import ArtifactCreate, ArtifactCreateOut, ArtifactListOut, ArtifactOut
from app.schemas.common import Page
from app.services import audit, object_store
from app.services.storage import object_key, presigned_upload_url
from app.services.tenant_repo import TenantContext, TenantRepo

router = APIRouter(prefix="/artifacts", tags=["updates"])

_UPLOAD_URL_TTL_S = 3600


async def _get_locked(db: AsyncSession, ctx: TenantContext, artifact_id: UUID) -> UpdateArtifact:
    artifact = (
        await db.execute(
            TenantRepo(db, ctx)
            .scoped(UpdateArtifact)
            .where(UpdateArtifact.id == artifact_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if artifact is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "artifact not found")
    return artifact


def _describe(artifact: UpdateArtifact) -> dict:
    return {
        "artifact_id": str(artifact.id),
        "version": artifact.version,
        "board": artifact.target_board_rev,
        "sha256": artifact.checksum_sha256,
    }


@router.get("", response_model=ArtifactListOut)
async def list_artifacts(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.viewer)),
):
    stmt = TenantRepo(db, ctx).scoped(UpdateArtifact)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = await db.scalars(
        stmt.order_by(UpdateArtifact.created_at.desc()).limit(limit).offset(offset)
    )
    return ArtifactListOut(
        items=[ArtifactOut.model_validate(r) for r in rows],
        page=Page(total=total, limit=limit, offset=offset),
    )


@router.post("", response_model=ArtifactCreateOut, status_code=status.HTTP_201_CREATED)
async def create_artifact(
    body: ArtifactCreate,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    """Register an artifact and return the URL to PUT the file to. It can be
    rolled out only once `complete` was called and HQ has verified the file."""
    artifact_id = uuid4()
    # Verification copies the file to its final key, which no upload URL covers,
    # so the file cannot be replaced afterwards.
    upload_key = object_key("artifact-upload", str(ctx.tenant_id), str(artifact_id))
    artifact = TenantRepo(db, ctx).stamp_tenant(
        UpdateArtifact(
            id=artifact_id,
            version=body.version,
            target_board_rev=body.board,
            filename=body.filename,
            size_bytes=body.size_bytes,
            checksum_sha256=body.sha256,
            storage_url=upload_key,
            created_by=ctx.user_id,
        )
    )
    db.add(artifact)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"version {body.version} for {body.board} already exists"
        ) from exc
    await audit.record(db, ctx, "artifact.create", payload=_describe(artifact))
    await db.commit()
    return ArtifactCreateOut(
        artifact=ArtifactOut.model_validate(artifact),
        upload_url=presigned_upload_url(upload_key, expires_in=_UPLOAD_URL_TTL_S),
    )


@router.post(
    "/{artifact_id}/complete", response_model=ArtifactOut, status_code=status.HTTP_202_ACCEPTED
)
async def complete_upload(
    artifact_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    """Tell HQ the file is there. A worker verifies it; poll the artifact."""
    artifact = await _get_locked(db, ctx, artifact_id)
    if artifact.state is not ArtifactState.uploading:
        raise HTTPException(status.HTTP_409_CONFLICT, f"artifact is {artifact.state.value}")
    stored = await asyncio.to_thread(object_store.size, artifact.storage_url)
    if stored is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "no file was uploaded")
    if stored != artifact.size_bytes:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"the uploaded file has {stored} bytes, expected {artifact.size_bytes}",
        )
    artifact.state = ArtifactState.verifying
    await audit.record(db, ctx, "artifact.upload", payload=_describe(artifact))
    await db.commit()
    return ArtifactOut.model_validate(artifact)


@router.delete("/{artifact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_artifact(
    artifact_id: UUID,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(require_role(UserRole.admin)),
):
    artifact = await _get_locked(db, ctx, artifact_id)
    used = await db.scalar(
        select(func.count())
        .select_from(UpdateRollout)
        .where(UpdateRollout.artifact_id == artifact.id)
    )
    if used:
        raise HTTPException(status.HTTP_409_CONFLICT, "the artifact belongs to a rollout")
    await audit.record(db, ctx, "artifact.delete", payload=_describe(artifact))
    await db.delete(artifact)
    await db.commit()
    await asyncio.to_thread(object_store.delete, artifact.storage_url)
