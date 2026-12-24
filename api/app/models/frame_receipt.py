import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, LargeBinary, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FrameReceipt(Base):
    """One row per durable device frame HQ has handled, written in the same
    transaction as the frame's data. The primary key is what makes a frame
    count once when a device resends it, on this gateway or on another.
    """

    __tablename__ = "device_frame_receipt"
    __table_args__ = (
        Index(
            "ix_device_frame_receipt_rejected_at",
            "received_at",
            postgresql_where=text("reject_reason IS NOT NULL"),
        ),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device.id", ondelete="CASCADE"), primary_key=True
    )
    spool_epoch: Mapped[str] = mapped_column(String(64), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Moved forward each time the device sends the frame again.
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Set when the frame can never be stored (bad timestamp, unknown value).
    # It is acked so it does not block the device's spool, and kept here.
    reject_reason: Mapped[str | None] = mapped_column(nullable=True)
    raw_frame: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
