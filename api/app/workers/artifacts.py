"""Verifies uploaded update artifacts: size, SHA-256, and that the package is
a signed .swu of the version the operator named."""

import asyncio
import hashlib
import logging

from sqlalchemy import select

from app.db.base import get_session_factory
from app.models.enums import ArtifactState
from app.models.mixins import utcnow
from app.models.update import UpdateArtifact
from app.services import object_store, swu
from app.services.storage import object_key

logger = logging.getLogger("workers.artifacts")


def _problem(key: str, size: int, sha256: str, version: str) -> str | None:
    digest, head, total = hashlib.sha256(), b"", 0
    for chunk in object_store.chunks(key):
        digest.update(chunk)
        total += len(chunk)
        if len(head) < swu.HEAD_BYTES:
            head += chunk[: swu.HEAD_BYTES - len(head)]
    if total != size:
        return f"the stored file has {total} bytes, expected {size}"
    if digest.hexdigest() != sha256:
        return f"SHA-256 is {digest.hexdigest()}, not the one given"
    try:
        found = swu.package_version(head)
    except swu.InvalidPackage as exc:
        return str(exc)
    if found != version:
        return f"the package says it is version {found!r}, not {version!r}"
    return None


async def verify_next() -> bool:
    """Verify one waiting artifact; False if there is none. The row stays
    locked meanwhile, so API replicas do not repeat each other's work, and a
    crash simply releases it."""
    async with get_session_factory()() as session:
        artifact = (
            await session.execute(
                select(UpdateArtifact)
                .where(UpdateArtifact.state == ArtifactState.verifying)
                .order_by(UpdateArtifact.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
        ).scalar_one_or_none()
        if artifact is None:
            return False
        upload_key = artifact.storage_url
        final_key = object_key("artifact", str(artifact.tenant_id), f"{artifact.id}.swu")
        # Copy first and check the copy: the upload URL may still be valid.
        await asyncio.to_thread(object_store.copy, upload_key, final_key)
        problem = await asyncio.to_thread(
            _problem, final_key, artifact.size_bytes, artifact.checksum_sha256, artifact.version
        )
        if problem:
            artifact.state = ArtifactState.rejected
            artifact.error = problem
        else:
            artifact.state = ArtifactState.ready
            artifact.storage_url = final_key
            artifact.verified_at = utcnow()
        await session.commit()
        logger.info("artifact %s: %s", artifact.id, problem or "verified")
    await asyncio.to_thread(object_store.delete, final_key if problem else upload_key)
    return True
