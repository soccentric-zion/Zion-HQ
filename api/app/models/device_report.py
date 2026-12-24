"""What a device says about itself over AgentLink, stored as reported."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Enum, Float, ForeignKey, Index, Integer
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AlarmState
from app.models.mixins import UUIDPKMixin, utcnow


class _DeviceReport(UUIDPKMixin):
    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device.id", ondelete="CASCADE"), index=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class DeviceEvent(Base, _DeviceReport):
    __tablename__ = "device_event"
    __table_args__ = (Index("ix_device_event_device_at", "device_id", "at"),)

    kind: Mapped[str] = mapped_column(index=True)
    actor: Mapped[str] = mapped_column(default="")
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DeviceHealth(Base, _DeviceReport):
    __tablename__ = "device_health"
    __table_args__ = (Index("ix_device_health_device_at", "device_id", "at"),)

    score: Mapped[float] = mapped_column(Float)
    factors: Mapped[dict] = mapped_column(JSONB, default=dict)
    degraded_units: Mapped[list] = mapped_column(JSONB, default=list)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DeviceConfigReport(Base, _DeviceReport):
    """Every ConfigReport received. ConfigPush holds the latest outcome."""

    __tablename__ = "device_config_report"

    revision: Mapped[int] = mapped_column(BigInteger)
    result: Mapped[str]  # ConfigReport.Result name, lower case
    error: Mapped[str] = mapped_column(default="")
    kept_local_paths: Mapped[list] = mapped_column(JSONB, default=list)


class DeviceUpdateProgress(Base, _DeviceReport):
    """Every UpdateProgress received. UpdateRolloutDevice holds the latest."""

    __tablename__ = "device_update_progress"

    # As sent by the device: an update started on site has no HQ rollout.
    rollout_id: Mapped[str] = mapped_column(default="", index=True)
    artifact_id: Mapped[str] = mapped_column(default="")
    phase: Mapped[str]  # UpdateProgress.Phase name, lower case
    percent: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str] = mapped_column(default="")
    running_version: Mapped[str] = mapped_column(default="")


class ReportedAlarm(Base, _DeviceReport):
    """One occurrence of an alarm sent as an AlarmEvent frame: opened when
    the device raises it, updated while it stays active, resolved when the
    device clears it.

    Not the same as ``DeviceAlarm`` (``alarms``): AlarmEvent.alarm_id packs
    domain/module/type/index and has no severity byte.
    """

    __tablename__ = "reported_alarm"
    __table_args__ = (Index("ix_reported_alarm_device_alarm", "device_id", "alarm_id"),)

    alarm_id: Mapped[int] = mapped_column(BigInteger)  # uint32
    name: Mapped[str] = mapped_column(default="")
    owner: Mapped[str] = mapped_column(default="")
    severity: Mapped[str]  # X.733 name as sent
    text: Mapped[str] = mapped_column(default="")
    state: Mapped[AlarmState] = mapped_column(
        Enum(AlarmState, name="alarm_state"), default=AlarmState.active, index=True
    )
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
