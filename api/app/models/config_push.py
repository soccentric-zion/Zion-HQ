import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, LargeBinary, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ConfigPushStatus
from app.models.mixins import TimestampMixin, UUIDPKMixin


class ConfigPush(Base, UUIDPKMixin, TimestampMixin):
    """A signed config document for one device. The API writes payload and
    signature; agent-gateway sends them unchanged and records the result.
    Only the highest revision of a device is ever sent.
    """

    __tablename__ = "config_push"
    __table_args__ = (
        UniqueConstraint("device_id", "revision", name="uq_config_push_device_revision"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device.id", ondelete="CASCADE"), index=True
    )
    revision: Mapped[int] = mapped_column(BigInteger)
    payload: Mapped[bytes] = mapped_column(LargeBinary)  # serialized ConfigPayload
    signature: Mapped[bytes] = mapped_column(LargeBinary)  # Ed25519 over payload
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[ConfigPushStatus] = mapped_column(
        Enum(ConfigPushStatus, name="config_push_status"),
        default=ConfigPushStatus.pending,
        index=True,
    )
    attempts: Mapped[int] = mapped_column(default=0)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(nullable=True)
    kept_local_paths: Mapped[list] = mapped_column(JSONB, default=list)
