import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPKMixin


class LogBundle(Base, UUIDPKMixin):
    __tablename__ = "log_bundle"
    __table_args__ = (
        UniqueConstraint("device_id", "request_ref", name="uq_log_bundle_device_request_ref"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device.id", ondelete="CASCADE"), index=True
    )
    storage_url: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    time_range_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    time_range_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # LogUploadRequest.request_ref: asking again returns the same object.
    request_ref: Mapped[str | None] = mapped_column(nullable=True)
    # The PendingCommand.command_id that asked for this upload, if any.
    command_id: Mapped[str | None] = mapped_column(index=True, nullable=True)
