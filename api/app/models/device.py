import uuid
from datetime import datetime

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, Float, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import PairingState
from app.models.mixins import TenantScopedMixin

if TYPE_CHECKING:
    from app.models.device_credential import DeviceCredential


class Device(Base, TenantScopedMixin):
    __tablename__ = "device"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_device_tenant_name"),)

    name: Mapped[str] = mapped_column(index=True)
    pairing_state: Mapped[PairingState] = mapped_column(
        Enum(PairingState, name="pairing_state"), default=PairingState.pending, index=True
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    online: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    # Operator-chosen group, e.g. "canary", for update rollouts.
    fleet_group: Mapped[str | None] = mapped_column(index=True, nullable=True)

    # Hardware identity, populated once the device actually pairs (Phase 2)
    # from Zion-Configuration's board manifest -- absent for pre-provisioned
    # (pending) devices.
    serial: Mapped[str | None] = mapped_column(nullable=True)
    board_rev: Mapped[str | None] = mapped_column(nullable=True)

    # The rest of DeviceIdentity, refreshed on every connection.
    board: Mapped[str | None] = mapped_column(nullable=True)
    hostname: Mapped[str | None] = mapped_column(nullable=True)
    os_version: Mapped[str | None] = mapped_column(nullable=True)
    suite_version: Mapped[str | None] = mapped_column(nullable=True)
    agent_version: Mapped[str | None] = mapped_column(nullable=True)
    # Last HQ config revision the device says it applied; 0 if none.
    config_revision: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    boot_id: Mapped[str | None] = mapped_column(nullable=True)
    boot_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    identity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Latest HealthReport (history is in device_health).
    health_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    health_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # The newest AgentLink stream. Only the gateway holding it sends commands.
    connection_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    credentials: Mapped[list["DeviceCredential"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )
