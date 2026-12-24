"""Per-frame-type business logic, kept out of servicer.py so the gRPC glue
stays readable. Each handler takes the open DB session for this frame and
the device it belongs to. Nothing here commits.
"""

import json
import logging
import math
import uuid
from datetime import datetime, UTC

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alarm import Alarm, AlarmRule
from app.models.backup import Backup
from app.models.config_push import ConfigPush
from app.models.device import Device
from app.models.device_report import (
    DeviceConfigReport,
    DeviceEvent,
    DeviceHealth,
    DeviceUpdateProgress,
    ReportedAlarm,
)
from app.models.enums import (
    AlarmState,
    CommandKind,
    CommandStatus,
    ConfigPushStatus,
    DeviceRolloutStatus,
    FaultSeverity,
    RolloutStatus,
)
from app.models.fault import Fault
from app.models.log_bundle import LogBundle
from app.models.pending_command import PendingCommand
from app.models.telemetry import TelemetrySample
from app.models.update import UpdateRollout, UpdateRolloutDevice
from app.services.storage import new_object_id, object_key, presigned_upload_url
from zionhq.agent_pb2 import (
    AlarmEvent,
    CommandAck,
    ConfigReport,
    DeviceIdentity,
    EventBatch,
    FaultEvent,
    HealthReport,
    Location,
    LogUploadRequest,
    TelemetryBatch,
    UpdateProgress,
)

logger = logging.getLogger("gateway.handlers")

UPLOAD_URL_TTL_S = 900
MAX_BIGINT = 2**63 - 1

_SEVERITY_MAP = {
    FaultEvent.INFO: FaultSeverity.info,
    FaultEvent.WARN: FaultSeverity.warn,
    FaultEvent.CRITICAL: FaultSeverity.critical,
}


class FrameRejected(ValueError):
    """The frame can never be stored, however often the device sends it."""


def _ms_to_dt(ms: int) -> datetime:
    """Device timestamp; 0 (not set) becomes the time of arrival."""
    if ms == 0:
        return datetime.now(UTC)
    try:
        return datetime.fromtimestamp(ms / 1000, tz=UTC)
    except (ValueError, OverflowError, OSError) as exc:
        raise FrameRejected(f"timestamp out of range: {ms}") from exc


def _text(value: str) -> str:
    """Postgres text cannot hold NUL."""
    return value.replace("\0", "")


def _finite(name: str, value: float) -> float:
    if not math.isfinite(value):
        raise FrameRejected(f"{name} is not a finite number")
    return value


def _bigint(name: str, value: int) -> int:
    if not 0 <= value <= MAX_BIGINT:
        raise FrameRejected(f"{name} is out of range: {value}")
    return value


def _enum_name(enum, value: int, name: str) -> str:
    """Lower-case name of a known, set (non-zero) enum value."""
    if value == 0 or value not in enum.values():
        raise FrameRejected(f"unknown {name}: {value}")
    return enum.Name(value).lower()


def _uuid_or_none(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


async def handle_identity(session: AsyncSession, device: Device, identity: DeviceIdentity) -> None:
    serial = _text(identity.serial)
    if device.serial and serial and device.serial != serial:
        logger.warning("device %s: serial changed from %s to %s", device.id, device.serial, serial)
    device.serial = serial or device.serial
    device.board = _text(identity.board) or device.board
    device.board_rev = _text(identity.hw_revision) or device.board_rev
    device.hostname = _text(identity.hostname) or None
    device.os_version = _text(identity.os_version) or None
    device.suite_version = _text(identity.suite_version) or None
    device.config_revision = _bigint("config_revision", identity.config_revision)
    device.boot_id = _text(identity.boot_id) or None
    device.boot_count = identity.boot_count
    device.identity_at = datetime.now(UTC)


def _event_detail(raw: str) -> dict:
    """detail_json as an object. Text that is not JSON is kept under "raw"."""
    raw = _text(raw)
    if not raw:
        return {}

    def refuse(constant: str):
        raise ValueError(f"{constant} is not JSON")

    try:
        detail = json.loads(raw, parse_constant=refuse)
        # Neither can be stored as JSONB: "\u0000", or half a surrogate pair.
        json.dumps(detail, ensure_ascii=False).encode()
        if "\\u0000" in raw:
            raise ValueError("holds an escaped NUL")
    except (ValueError, RecursionError):
        return {"raw": raw}
    return detail if isinstance(detail, dict) else {"value": detail}


async def handle_event_batch(session: AsyncSession, device: Device, batch: EventBatch) -> None:
    for event in batch.events:
        session.add(
            DeviceEvent(
                device_id=device.id,
                kind=_text(event.kind),
                actor=_text(event.actor),
                detail=_event_detail(event.detail_json),
                at=_ms_to_dt(event.at_unix_ms),
            )
        )


async def handle_alarm_event(session: AsyncSession, device: Device, event: AlarmEvent) -> None:
    at = _ms_to_dt(event.at_unix_ms)
    severity = _text(event.severity).lower() or "indeterminate"
    active = event.active and severity != "cleared"
    alarm = (
        await session.execute(
            select(ReportedAlarm)
            .where(
                ReportedAlarm.device_id == device.id,
                ReportedAlarm.alarm_id == event.alarm_id,
                ReportedAlarm.resolved_at.is_(None),
            )
            .order_by(ReportedAlarm.triggered_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if not active:
        if alarm is None:
            logger.info("device %s cleared alarm %d, which is not open", device.id, event.alarm_id)
            return
        alarm.state = AlarmState.resolved
        alarm.resolved_at = alarm.updated_at = at
        return

    if alarm is None:
        alarm = ReportedAlarm(
            device_id=device.id,
            alarm_id=event.alarm_id,
            state=AlarmState.active,
            triggered_at=at,
        )
        session.add(alarm)
    alarm.name = _text(event.name)
    alarm.owner = _text(event.owner)
    alarm.severity = severity
    alarm.text = _text(event.text)
    alarm.updated_at = at


async def handle_health(session: AsyncSession, device: Device, report: HealthReport) -> None:
    score = _finite("score", report.score)
    at = _ms_to_dt(report.at_unix_ms)
    session.add(
        DeviceHealth(
            device_id=device.id,
            score=score,
            factors={_text(k): _finite(f"factor {k}", v) for k, v in report.factors.items()},
            degraded_units=[_text(u) for u in report.degraded_units],
            at=at,
        )
    )
    device.health_score = score
    device.health_at = at


_CONFIG_STATUS = {
    ConfigReport.APPLIED: ConfigPushStatus.applied,
    ConfigReport.PARTIAL: ConfigPushStatus.partial,
    ConfigReport.REJECTED_SIGNATURE: ConfigPushStatus.rejected,
    ConfigReport.REJECTED_INVALID: ConfigPushStatus.rejected,
    ConfigReport.ROLLED_BACK: ConfigPushStatus.rolled_back,
}


async def handle_config_report(session: AsyncSession, device: Device, report: ConfigReport) -> None:
    result = _enum_name(ConfigReport.Result, report.result, "config result")
    revision = _bigint("revision", report.revision)
    kept = [_text(p) for p in report.kept_local_paths]
    session.add(
        DeviceConfigReport(
            device_id=device.id,
            revision=revision,
            result=result,
            error=_text(report.error),
            kept_local_paths=kept,
        )
    )
    status = _CONFIG_STATUS[report.result]
    took_effect = status in (ConfigPushStatus.applied, ConfigPushStatus.partial)
    if took_effect:
        device.config_revision = max(device.config_revision, revision)

    push = (
        await session.execute(
            select(ConfigPush)
            .where(ConfigPush.device_id == device.id, ConfigPush.revision == revision)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if push is None:
        logger.warning("device %s reported unknown config revision %d", device.id, revision)
        return
    if status == ConfigPushStatus.rejected and push.status in (
        ConfigPushStatus.applied,
        ConfigPushStatus.partial,
    ):
        # A copy sent twice is refused as not newer; the first one counted.
        return
    push.status = status
    push.reported_at = datetime.now(UTC)
    push.error = _text(report.error) or (None if took_effect else result)
    push.kept_local_paths = kept


_ROLLOUT_STATUS = {
    UpdateProgress.DOWNLOADING: DeviceRolloutStatus.applying,
    UpdateProgress.INSTALLING: DeviceRolloutStatus.applying,
    UpdateProgress.REBOOTING: DeviceRolloutStatus.applying,
    UpdateProgress.TRIAL: DeviceRolloutStatus.applying,
    UpdateProgress.CONFIRMED: DeviceRolloutStatus.succeeded,
    UpdateProgress.FAILED: DeviceRolloutStatus.failed,
    UpdateProgress.ROLLED_BACK: DeviceRolloutStatus.failed,
}


async def handle_update_progress(
    session: AsyncSession, device: Device, progress: UpdateProgress
) -> None:
    phase = _enum_name(UpdateProgress.Phase, progress.phase, "update phase")
    percent = min(progress.percent, 100)
    detail = _text(progress.detail)
    session.add(
        DeviceUpdateProgress(
            device_id=device.id,
            rollout_id=_text(progress.rollout_id),
            artifact_id=_text(progress.artifact_id),
            phase=phase,
            percent=percent,
            detail=detail,
            running_version=_text(progress.running_version),
        )
    )
    rollout_id = _uuid_or_none(progress.rollout_id)
    row = rollout_id and await session.get(
        UpdateRolloutDevice, {"rollout_id": rollout_id, "device_id": device.id}
    )
    if not row:
        return  # started on site, or for a rollout that was deleted
    row.phase = phase
    row.percent = percent
    row.detail = detail
    row.running_version = _text(progress.running_version)
    row.progress_at = datetime.now(UTC)
    status = _ROLLOUT_STATUS[progress.phase]
    failed = status == DeviceRolloutStatus.failed
    await _set_rollout_status(session, row, status, (detail or phase) if failed else None)


async def _set_rollout_status(
    session: AsyncSession, row: UpdateRolloutDevice, status: DeviceRolloutStatus, error: str | None
) -> None:
    unfinished = (DeviceRolloutStatus.pending, DeviceRolloutStatus.applying)
    row.status = status
    row.error = error
    if status in unfinished:
        return
    row.applied_at = datetime.now(UTC)
    # Locked before looking at the others: two devices finishing at once must
    # not each see the other as still running.
    rollout = await session.get(UpdateRollout, row.rollout_id, with_for_update=True)
    statuses = (
        await session.execute(
            select(UpdateRolloutDevice.status).where(
                UpdateRolloutDevice.rollout_id == row.rollout_id
            )
        )
    ).scalars().all()
    if (
        rollout
        and rollout.status in (RolloutStatus.pending, RolloutStatus.in_progress)
        and not any(s in unfinished for s in statuses)
    ):
        rollout.status = RolloutStatus.completed
        rollout.completed_at = datetime.now(UTC)


async def handle_telemetry_batch(
    session: AsyncSession, device: Device, batch: TelemetryBatch
) -> None:
    rows = []
    for sample in batch.samples:
        if not math.isfinite(sample.value):
            logger.warning("device %s: %s is not a finite number", device.id, sample.metric)
            continue
        rows.append(
            {
                "device_id": device.id,
                "recorded_at": _ms_to_dt(sample.recorded_at_unix_ms),
                "metric": _text(sample.metric),
                "value": sample.value,
                "tags": {_text(k): _text(v) for k, v in sample.tags.items()},
            }
        )
    if batch.HasField("location") and (batch.location.lat or batch.location.lon):
        loc = batch.location
        rows.append(
            {
                "device_id": device.id,
                "recorded_at": _ms_to_dt(loc.recorded_at_unix_ms),
                "metric": "location",
                "value": 0.0,
                "tags": {
                    "lat": str(_finite("lat", loc.lat)),
                    "lon": str(_finite("lon", loc.lon)),
                    "accuracy_m": str(_finite("accuracy_m", loc.accuracy_m)),
                    "source": Location.Source.Name(loc.source)
                    if loc.source in Location.Source.values()
                    else "UNKNOWN",
                },
            }
        )
    if rows:
        await session.execute(insert(TelemetrySample), rows)


async def handle_log_upload_request(
    session: AsyncSession, device: Device, req: LogUploadRequest
) -> tuple[str, str, int]:
    """Creates the LogBundle/Backup row eagerly (there is no upload-complete
    message; Backup.completed_at follows from the CommandAck) and returns
    (request_ref, presigned_put_url, expires_in_s) for the SignedUploadUrl
    response frame. Asking again with the same request_ref returns a fresh URL
    for the same object.
    """
    is_backup = req.kind == LogUploadRequest.BACKUP
    model = Backup if is_backup else LogBundle
    object_id = new_object_id()
    request_ref = _text(req.request_ref) or None
    values = {
        "id": object_id,
        "device_id": device.id,
        "storage_url": object_key(
            "backup" if is_backup else "log_bundle", str(device.id), str(object_id)
        ),
        "size_bytes": _bigint("size_bytes_estimate", req.size_bytes_estimate),
        "request_ref": request_ref,
        "command_id": await _own_command_id(session, device, req.command_id),
    }
    if is_backup:
        values["created_at"] = datetime.now(UTC)
    else:
        values["uploaded_at"] = datetime.now(UTC)
        values["time_range_start"] = _ms_to_dt(req.time_range_start_unix_ms)
        values["time_range_end"] = _ms_to_dt(req.time_range_end_unix_ms)

    key = (
        await session.execute(
            pg_insert(model)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["device_id", "request_ref"])
            .returning(model.storage_url)
        )
    ).scalar_one_or_none()
    if key is None:
        key = (
            await session.execute(
                select(model.storage_url).where(
                    model.device_id == device.id, model.request_ref == request_ref
                )
            )
        ).scalar_one()

    url = presigned_upload_url(key, expires_in=UPLOAD_URL_TTL_S)
    return req.request_ref or str(object_id), url, UPLOAD_URL_TTL_S


async def _own_command_id(session: AsyncSession, device: Device, command_id: str) -> str | None:
    """command_id if it names a command given to this device."""
    if not command_id:
        return None
    found = (
        await session.execute(
            select(PendingCommand.command_id).where(
                PendingCommand.command_id == _text(command_id),
                PendingCommand.device_id == device.id,
            )
        )
    ).scalar_one_or_none()
    if found is None:
        logger.warning("device %s: upload for unknown command %r", device.id, command_id)
    return found


async def _evaluate_fault_alarms(session: AsyncSession, device: Device, fault: Fault) -> None:
    rules = (
        await session.execute(
            select(AlarmRule).where(
                AlarmRule.tenant_id == device.tenant_id, AlarmRule.enabled.is_(True)
            )
        )
    ).scalars().all()
    for rule in rules:
        cond = rule.condition or {}
        if cond.get("kind") != "fault_code":
            continue
        severity_filter = cond.get("severity")
        code_filter = cond.get("code")
        if severity_filter and severity_filter != fault.severity.value:
            continue
        if code_filter and code_filter != fault.code:
            continue
        session.add(
            Alarm(
                alarm_rule_id=rule.id,
                device_id=device.id,
                state=AlarmState.active,
                triggered_at=fault.raised_at,
                source_fault_id=fault.id,
            )
        )


async def handle_fault_event(session: AsyncSession, device: Device, event: FaultEvent) -> None:
    at = _ms_to_dt(event.at_unix_ms)
    if event.kind == FaultEvent.CLEARED:
        code = _text(event.fault_code_ref or event.code)
        open_fault = (
            await session.execute(
                select(Fault)
                .where(Fault.device_id == device.id, Fault.code == code, Fault.cleared_at.is_(None))
                .order_by(Fault.raised_at.desc())
            )
        ).scalars().first()
        if open_fault:
            open_fault.cleared_at = at
        return

    fault = Fault(
        device_id=device.id,
        code=_text(event.code),
        severity=_SEVERITY_MAP.get(event.severity, FaultSeverity.info),
        message=_text(event.message),
        raised_at=at,
    )
    session.add(fault)
    await session.flush()
    await _evaluate_fault_alarms(session, device, fault)


async def handle_command_ack(session: AsyncSession, device: Device, ack: CommandAck) -> None:
    command = (
        await session.execute(
            select(PendingCommand)
            .where(
                PendingCommand.command_id == _text(ack.command_id),
                PendingCommand.device_id == device.id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if command is None:
        logger.warning("device %s acked unknown command %r", device.id, ack.command_id)
        return
    if command.status in (CommandStatus.succeeded, CommandStatus.failed):
        return  # the device answers a command it was sent twice twice
    now = datetime.now(UTC)
    # Also from expired or cancelled: it had been sent, and did run.
    command.status = CommandStatus.succeeded if ack.success else CommandStatus.failed
    command.acked_at = now
    command.error = None if ack.success else (_text(ack.error) or "failed without a reason")

    if command.kind == CommandKind.take_backup_now and ack.success:
        await session.execute(
            update(Backup)
            .where(Backup.device_id == device.id, Backup.command_id == command.command_id)
            .values(completed_at=now)
        )
    elif command.kind == CommandKind.restore and ack.success:
        backup_id = _uuid_or_none(str(command.payload.get("backup_id", "")))
        backup = backup_id and await session.get(Backup, backup_id)
        if backup and backup.device_id == device.id:
            backup.restored_at = now
    elif command.kind == CommandKind.apply_update:
        rollout_id = _uuid_or_none(str(command.payload.get("rollout_id", "")))
        row = rollout_id and await session.get(
            UpdateRolloutDevice, {"rollout_id": rollout_id, "device_id": device.id}
        )
        if row:
            status = (
                DeviceRolloutStatus.succeeded if ack.success else DeviceRolloutStatus.failed
            )
            await _set_rollout_status(session, row, status, command.error)
