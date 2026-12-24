import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import CommandKind, CommandStatus
from app.models.mixins import TimestampMixin, UUIDPKMixin


class PendingCommand(Base, UUIDPKMixin, TimestampMixin):
    """Cross-process handoff for ops commands: the REST API and
    agent-gateway are separate deployables (ARCHITECTURE.md §2) with no
    direct RPC between them, so a command an operator triggers via the API
    is delivered by the agent-gateway replica that holds the device's
    connection, which polls this table.

    Delivery is at least once, always with the same command_id: a row is sent
    again after a reconnect or a retry interval until the device acks it or
    expires_at passes.
    """

    __tablename__ = "pending_command"

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device.id", ondelete="CASCADE"), index=True
    )
    # Correlates back to this row via CommandAck.command_id -- see
    # agent-gateway/gateway/handlers.py::handle_command_ack for the
    # "update:{rollout_id}" / "restore:{backup_id}" encoding.
    command_id: Mapped[str] = mapped_column(unique=True, index=True)
    kind: Mapped[CommandKind] = mapped_column(Enum(CommandKind, name="command_kind"))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[CommandStatus] = mapped_column(
        Enum(CommandStatus, name="command_status"), default=CommandStatus.pending, index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(default=0)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    acked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(nullable=True)
