"""Deletes old device reports.

One replica at a time, in small transactions: each step takes an advisory
lock, deletes one batch from every table and commits.

Receipts of stored frames are left alone. They are what recognises a frame
sent again, and only agent-gateway knows which ones the device is past; it
forgets those itself (gateway/receipts.py). A refused frame stored nothing, so
forgetting its receipt cannot make anything count twice.
"""

import logging
from datetime import datetime, timedelta, UTC

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.orm import aliased

from app.config import get_settings
from app.db.base import get_session_factory
from app.models.device_report import (
    DeviceConfigReport,
    DeviceEvent,
    DeviceHealth,
    DeviceUpdateProgress,
    ReportedAlarm,
)
from app.models.frame_receipt import FrameReceipt
from app.models.telemetry import TelemetrySample

logger = logging.getLogger("workers.retention")

BATCH_ROWS = 5000
LOCK_KEY = 0x7A68_7172_6574  # "zhqret"; any constant no other lock uses


def _rules() -> list[tuple]:
    """(model, days, column that ages, further conditions)"""
    settings = get_settings()
    events = settings.event_retention_days
    newer = aliased(DeviceHealth)
    return [
        (TelemetrySample, settings.telemetry_retention_days, TelemetrySample.recorded_at, []),
        (
            DeviceHealth,
            settings.health_retention_days,
            DeviceHealth.received_at,
            # The last report stays: it is what the device page shows.
            [
                select(newer.id)
                .where(newer.device_id == DeviceHealth.device_id, newer.at > DeviceHealth.at)
                .exists()
            ],
        ),
        (DeviceEvent, events, DeviceEvent.received_at, []),
        (DeviceConfigReport, events, DeviceConfigReport.received_at, []),
        (DeviceUpdateProgress, events, DeviceUpdateProgress.received_at, []),
        (
            ReportedAlarm,
            events,
            ReportedAlarm.received_at,
            [ReportedAlarm.resolved_at.is_not(None)],
        ),
        (FrameReceipt, events, FrameReceipt.received_at, [FrameReceipt.reject_reason.is_not(None)]),
    ]


async def delete_expired() -> bool:
    """Deletes one batch per table. True if there may be more to delete."""
    now = datetime.now(UTC)
    more = False
    async with get_session_factory()() as session:
        if not await session.scalar(select(func.pg_try_advisory_xact_lock(LOCK_KEY))):
            return False  # another replica is at it
        for model, days, column, conditions in _rules():
            if days == 0:
                continue
            key = tuple_(*model.__table__.primary_key.columns)
            batch = (
                select(*model.__table__.primary_key.columns)
                .where(column < now - timedelta(days=days), *conditions)
                .limit(BATCH_ROWS)
                # Not waiting for rows a deleted device is taking with it.
                .with_for_update(skip_locked=True, of=model)
            )
            result = await session.execute(
                delete(model).where(key.in_(batch)).execution_options(synchronize_session=False)
            )
            if result.rowcount:
                logger.info("deleted %d old rows of %s", result.rowcount, model.__tablename__)
            more = more or result.rowcount == BATCH_ROWS
        await session.commit()
    return more
