import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ArtifactState, DeviceRolloutStatus, RolloutStatus, RolloutTarget
from app.models.mixins import TenantScopedMixin, UUIDPKMixin, utcnow


class UpdateArtifact(Base, TenantScopedMixin):
    __tablename__ = "update_artifact"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "version", "target_board_rev", name="uq_artifact_tenant_version_board"
        ),
    )

    version: Mapped[str]
    target_board_rev: Mapped[str]  # DeviceIdentity.board: kv260 / kr260
    storage_url: Mapped[str]
    # As given by the uploader. HQ compares it with the stored file before the
    # artifact becomes ready, and devices compare it again.
    checksum_sha256: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    filename: Mapped[str] = mapped_column(default="", server_default="")
    state: Mapped[ArtifactState] = mapped_column(
        Enum(ArtifactState, name="artifact_state"),
        default=ArtifactState.uploading,
        server_default=ArtifactState.uploading.value,
        index=True,
    )
    error: Mapped[str | None] = mapped_column(nullable=True)  # why it was rejected
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )


class UpdateRollout(Base, UUIDPKMixin):
    __tablename__ = "update_rollout"

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("update_artifact.id", ondelete="CASCADE"), index=True
    )
    target: Mapped[RolloutTarget] = mapped_column(Enum(RolloutTarget, name="rollout_target"))
    # Populated when target == specific_devices / device_group; e.g.
    # {"device_ids": [...]}, {"group": "canary"}. `all` leaves this empty.
    target_selector: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[RolloutStatus] = mapped_column(
        Enum(RolloutStatus, name="rollout_status"), default=RolloutStatus.pending
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )
    # In order: {"group": "canary"} or {"percent": 25}, a running share of all
    # targets. The last one is always {"percent": 100}.
    stages: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    current_stage: Mapped[int] = mapped_column(default=0, server_default="0")
    # Halt once this many devices have failed (since the last resume).
    max_failures: Mapped[int] = mapped_column(default=1, server_default="1")
    accepted_failures: Mapped[int] = mapped_column(default=0, server_default="0")
    # A device that got the command must confirm within this time.
    device_timeout_min: Mapped[int] = mapped_column(default=120, server_default="120")
    # Devices that stay offline this long after the start are skipped.
    offline_timeout_h: Mapped[int] = mapped_column(default=168, server_default="168")
    halt_reason: Mapped[str | None] = mapped_column(nullable=True)


class UpdateRolloutDevice(Base):
    __tablename__ = "update_rollout_device"

    rollout_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("update_rollout.id", ondelete="CASCADE"), primary_key=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[DeviceRolloutStatus] = mapped_column(
        Enum(DeviceRolloutStatus, name="device_rollout_status"), default=DeviceRolloutStatus.pending
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(nullable=True)
    # Latest UpdateProgress for this device (history: device_update_progress).
    phase: Mapped[str | None] = mapped_column(nullable=True)
    percent: Mapped[int | None] = mapped_column(nullable=True)
    detail: Mapped[str | None] = mapped_column(nullable=True)
    running_version: Mapped[str | None] = mapped_column(nullable=True)
    progress_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Index into UpdateRollout.stages.
    stage: Mapped[int] = mapped_column(default=0, server_default="0")
    # The ApplyUpdate now or last sent, and when it was queued.
    command_id: Mapped[str | None] = mapped_column(nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
