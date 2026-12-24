import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPKMixin


class Backup(Base, UUIDPKMixin):
    __tablename__ = "backup"
    __table_args__ = (
        UniqueConstraint("device_id", "request_ref", name="uq_backup_device_request_ref"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device.id", ondelete="CASCADE"), index=True
    )
    storage_url: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # LogUploadRequest.request_ref: asking again returns the same object.
    request_ref: Mapped[str | None] = mapped_column(nullable=True)
    # The PendingCommand.command_id that asked for this upload, if any.
    command_id: Mapped[str | None] = mapped_column(index=True, nullable=True)
    # Set when the device acks that command. The row exists from the moment the
    # upload URL is issued, so without this the object may be missing.
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
