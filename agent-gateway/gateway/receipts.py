"""Once-only storage of durable frames.

A device keeps a frame with a non-zero seq until a FrameAck covers it, and
sends it again after a reconnect. The receipt is written in the transaction
that stores the frame's data, so the two commit together, and a second copy
(on this stream, an older one, or another gateway replica) waits for that
commit and is then recognised.

The device must send durable frames in seq order on each stream, starting with
the oldest it still holds: FrameAck covers everything up to the acked seq. A
gap is accepted, because the device may drop old telemetry when its spool is
full.
"""

import uuid
from datetime import datetime, timedelta, UTC

from sqlalchemy import and_, delete, func, literal_column, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.frame_receipt import FrameReceipt

MAX_EPOCH_LENGTH = 64
MAX_SEQ = 2**63 - 1  # what a Postgres bigint holds


def problem_with(spool_epoch: str, seq: int) -> str | None:
    if not spool_epoch or len(spool_epoch) > MAX_EPOCH_LENGTH or not spool_epoch.isprintable():
        return "a durable frame needs a spool_epoch of 1 to 64 printable characters"
    if seq > MAX_SEQ:
        return "seq is too large"
    return None


async def claim(session: AsyncSession, device_id: uuid.UUID, spool_epoch: str, seq: int) -> bool:
    """True the first time this frame is seen."""
    stmt = insert(FrameReceipt).values(device_id=device_id, spool_epoch=spool_epoch, seq=seq)
    result = await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["device_id", "spool_epoch", "seq"],
            # Seen again: the device may not have our ack yet, so keep it.
            set_={"received_at": func.now()},
        ).returning(literal_column("(xmax = 0)"))
    )
    return result.scalar_one()


async def prune(
    session: AsyncSession, device_id: uuid.UUID, spool_epoch: str, seq: int, keep_days: int
) -> None:
    """Forget old receipts of frames before `seq`, which the device is past."""
    await session.execute(
        delete(FrameReceipt).where(
            FrameReceipt.device_id == device_id,
            FrameReceipt.reject_reason.is_(None),
            FrameReceipt.received_at < datetime.now(UTC) - timedelta(days=keep_days),
            or_(
                FrameReceipt.spool_epoch != spool_epoch,
                and_(FrameReceipt.spool_epoch == spool_epoch, FrameReceipt.seq < seq),
            ),
        )
    )
