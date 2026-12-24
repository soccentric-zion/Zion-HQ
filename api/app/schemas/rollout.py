from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import DeviceRolloutStatus, RolloutStatus, RolloutTarget
from app.schemas.common import GroupName, Page

class Stage(BaseModel):
    """Either a device group, or a running share of all targets."""

    model_config = ConfigDict(extra="forbid")

    group: GroupName | None = None
    percent: int | None = Field(default=None, ge=1, le=100)

    @model_validator(mode="after")
    def _one_of(self) -> "Stage":
        if (self.group is None) == (self.percent is None):
            raise ValueError("a stage is either a group or a percentage")
        return self


class RolloutCreate(BaseModel):
    artifact_id: UUID
    target: RolloutTarget = RolloutTarget.all
    group: GroupName | None = None
    device_ids: list[UUID] = Field(default=[], max_length=10_000)
    stages: list[Stage] = Field(min_length=1, max_length=20)
    max_failures: int = Field(default=1, ge=1, le=10_000)
    device_timeout_min: int = Field(default=120, ge=15, le=24 * 60)
    offline_timeout_h: int = Field(default=168, ge=1, le=24 * 90)

    @model_validator(mode="after")
    def _consistent(self) -> "RolloutCreate":
        if (self.group is not None) != (self.target is RolloutTarget.device_group):
            raise ValueError("group goes with target device_group")
        if bool(self.device_ids) != (self.target is RolloutTarget.specific_devices):
            raise ValueError("device_ids goes with target specific_devices")
        percents = [s.percent for s in self.stages if s.percent is not None]
        if percents != sorted(set(percents)):
            raise ValueError("percentages must increase from stage to stage")
        if self.stages[-1].percent != 100:
            raise ValueError("the last stage must be 100 percent")
        return self


class RolloutOut(BaseModel):
    id: UUID
    artifact_id: UUID
    version: str
    board: str
    target: RolloutTarget
    target_selector: dict
    status: RolloutStatus
    halt_reason: str | None
    stages: list[Stage]
    current_stage: int
    max_failures: int
    device_timeout_min: int
    offline_timeout_h: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    # Devices by status, e.g. {"pending": 8, "succeeded": 2}.
    counts: dict[DeviceRolloutStatus, int]


class RolloutListOut(BaseModel):
    items: list[RolloutOut]
    page: Page


class RolloutDeviceOut(BaseModel):
    device_id: UUID
    device_name: str
    online: bool
    stage: int
    status: DeviceRolloutStatus
    phase: str | None
    percent: int | None
    detail: str | None
    error: str | None
    running_version: str | None
    dispatched_at: datetime | None
    progress_at: datetime | None


class RolloutDeviceListOut(BaseModel):
    items: list[RolloutDeviceOut]
    page: Page
