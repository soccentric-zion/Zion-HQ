import asyncio
from datetime import datetime, timedelta, UTC

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.db.base import get_session_factory
from app.models.device import Device
from app.models.device_report import (
    DeviceConfigReport,
    DeviceEvent,
    DeviceHealth,
    DeviceUpdateProgress,
    ReportedAlarm,
)
from app.models.frame_receipt import FrameReceipt
from app.models.telemetry import TelemetrySample
from app.workers import retention
from tests.factories import make_tenant

NOW = datetime.now(UTC)


def ago(days):
    return NOW - timedelta(days=days)


@pytest.fixture
async def device_id(db_session):
    tenant = await make_tenant(db_session)
    device = Device(tenant_id=tenant.id, name="d")
    db_session.add(device)
    await db_session.commit()
    return device.id


async def values(db_session, column):
    return sorted(await db_session.scalars(select(column)))


async def test_deletes_only_what_is_past_its_days(db_session, device_id):
    d = device_id
    for days in (89, 91):
        db_session.add(TelemetrySample(device_id=d, metric="m", value=days, recorded_at=ago(days)))
    for days in (364, 366):
        at = ago(days)
        db_session.add_all(
            [
                DeviceEvent(device_id=d, kind=str(days), at=at, received_at=at),
                DeviceConfigReport(device_id=d, revision=days, result="applied", received_at=at),
                DeviceUpdateProgress(device_id=d, phase="failed", percent=days, received_at=at),
            ]
        )
    await db_session.commit()

    assert await retention.delete_expired() is False
    assert await values(db_session, TelemetrySample.value) == [89]
    assert await values(db_session, DeviceEvent.kind) == ["364"]
    assert await values(db_session, DeviceConfigReport.revision) == [364]
    assert await values(db_session, DeviceUpdateProgress.percent) == [364]


async def test_the_last_health_report_stays(db_session, device_id):
    for days in (200, 300):
        db_session.add(
            DeviceHealth(device_id=device_id, score=days, at=ago(days), received_at=ago(days))
        )
    await db_session.commit()
    await retention.delete_expired()
    assert await values(db_session, DeviceHealth.score) == [200]


async def test_receipts_that_recognise_a_resent_frame_stay(db_session, device_id):
    # A device offline for two years may still hold frames whose ack was lost.
    for seq, reason in ((1, None), (2, "bad timestamp"), (3, None)):
        db_session.add(
            FrameReceipt(
                device_id=device_id, spool_epoch="e", seq=seq,
                received_at=ago(730), reject_reason=reason,
            )
        )
    await db_session.commit()
    await retention.delete_expired()
    assert await values(db_session, FrameReceipt.seq) == [1, 3]


async def test_works_in_batches_and_zero_keeps_for_ever(db_session, device_id, monkeypatch):
    monkeypatch.setattr(retention, "BATCH_ROWS", 2)
    monkeypatch.setattr(get_settings(), "event_retention_days", 0)
    d, old = device_id, ago(999)
    for i in range(3):
        db_session.add(TelemetrySample(device_id=d, metric="m", value=i, recorded_at=old))
        db_session.add(DeviceEvent(device_id=d, kind="k", at=old, received_at=old))
    await db_session.commit()

    assert await retention.delete_expired() is True
    assert len(await values(db_session, TelemetrySample.value)) == 1
    assert await retention.delete_expired() is False
    assert await values(db_session, TelemetrySample.value) == []
    assert len(await values(db_session, DeviceEvent.kind)) == 3


async def test_one_replica_at_a_time(db_session, device_id):
    db_session.add(TelemetrySample(device_id=device_id, metric="m", value=1, recorded_at=ago(99)))
    await db_session.commit()
    async with get_session_factory()() as other:
        await other.scalar(select(func.pg_try_advisory_xact_lock(retention.LOCK_KEY)))
        assert await asyncio.wait_for(retention.delete_expired(), 5) is False
        assert await values(db_session, TelemetrySample.value) == [1]
    await retention.delete_expired()
    assert await values(db_session, TelemetrySample.value) == []


async def test_an_alarm_still_active_stays(db_session, device_id):
    old = ago(500)
    for alarm_id, resolved_at in ((1, None), (2, old)):
        db_session.add(
            ReportedAlarm(
                device_id=device_id, alarm_id=alarm_id, severity="major",
                triggered_at=old, updated_at=old, received_at=old, resolved_at=resolved_at,
            )
        )
    await db_session.commit()
    await retention.delete_expired()
    assert await values(db_session, ReportedAlarm.alarm_id) == [1]
