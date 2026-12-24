"""Queueing of device commands. agent-gateway delivers them (see
PendingCommand); nothing here talks to a device directly."""

import uuid
from datetime import datetime, timedelta, UTC

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.device import Device
from app.models.enums import CommandKind, PairingState
from app.models.pending_command import PendingCommand
from app.schemas.command import ConfirmDevice

# The prefix agent-gateway uses to route a CommandAck, see
# agent-gateway/gateway/handlers.py::handle_command_ack.
_PREFIX = {
    CommandKind.take_backup_now: "backup",
    CommandKind.restore: "restore",
    CommandKind.factory_reset: "factory_reset",
    CommandKind.apply_update: "update",
}


# A device that stays offline longer must not be reset or restored by a
# request everyone has forgotten.
_VALID_FOR = timedelta(hours=24)


def require_confirmation(device: Device, body: ConfirmDevice) -> None:
    if body.confirm_name != device.name:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "confirm_name does not match the device name"
        )


def queue_command(
    db: AsyncSession,
    device: Device,
    kind: CommandKind,
    *,
    ref: str | None = None,
    payload: dict | None = None,
    valid_for: timedelta = _VALID_FOR,
) -> str:
    """Add a command for `device` to the session and return its command_id.

    Every call makes a new id: a device runs an id once, so asking for the
    same restore a second time must not reuse the first one's.
    """
    if device.pairing_state is not PairingState.authorized:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"device is {device.pairing_state.value}, it cannot receive commands",
        )
    parts = [_PREFIX[kind], ref, str(uuid.uuid4())]
    command_id = ":".join(p for p in parts if p)
    db.add(
        PendingCommand(
            device_id=device.id,
            command_id=command_id,
            kind=kind,
            payload=payload or {},
            expires_at=datetime.now(UTC) + valid_for,
        )
    )
    return command_id
