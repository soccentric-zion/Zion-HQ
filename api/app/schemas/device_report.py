from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import AlarmState, CommandKind, CommandStatus
from app.schemas.common import Page


class _Row(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DeviceEventOut(_Row):
    id: UUID
    kind: str
    actor: str
    detail: dict
    at: datetime
    received_at: datetime


class DeviceEventListOut(BaseModel):
    items: list[DeviceEventOut]
    page: Page


class DeviceHealthOut(_Row):
    id: UUID
    score: float
    factors: dict[str, float]
    degraded_units: list[str]
    at: datetime


class DeviceHealthListOut(BaseModel):
    items: list[DeviceHealthOut]
    page: Page


class ReportedAlarmOut(_Row):
    id: UUID
    alarm_id: int
    name: str
    owner: str
    severity: str
    text: str
    state: AlarmState
    triggered_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class ReportedAlarmListOut(BaseModel):
    items: list[ReportedAlarmOut]
    page: Page


class CommandOut(_Row):
    # Without the payload: it holds storage locations.
    command_id: str
    kind: CommandKind
    status: CommandStatus
    error: str | None
    attempts: int
    created_at: datetime
    expires_at: datetime | None
    delivered_at: datetime | None
    acked_at: datetime | None


class CommandListOut(BaseModel):
    items: list[CommandOut]
    page: Page
