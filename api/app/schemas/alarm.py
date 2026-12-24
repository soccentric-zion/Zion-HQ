from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AlarmState, FaultSeverity
from app.schemas.common import Page


class AlarmOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    alarm_rule_id: UUID
    device_id: UUID
    state: AlarmState
    triggered_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None


class RuleAlarmOut(AlarmOut):
    rule_name: str
    fault_code: str | None


class RuleAlarmListOut(BaseModel):
    items: list[RuleAlarmOut]
    page: Page


class FaultCondition(BaseModel):
    """Matches faults by severity, by code, or both. The only kind of rule
    agent-gateway evaluates."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["fault_code"]
    severity: FaultSeverity | None = None
    code: str | None = Field(default=None, min_length=1, max_length=200)


class AlarmRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    condition: FaultCondition
    notify_channels: dict = {}
    enabled: bool = True


class AlarmRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    condition: dict
    notify_channels: dict
    enabled: bool
