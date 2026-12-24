"""Device-side auth: pairing-token redemption and long-lived credential
validation. Mirrors the password/token discipline the REST API uses --
only hashes are ever stored or compared (app.services.credentials).
"""

import uuid
from datetime import datetime, UTC

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.device import Device
from app.models.device_credential import DeviceCredential
from app.models.enums import CredentialKind, PairingState
from app.services.credentials import generate_token, hash_token


class PairingError(Exception):
    """Sent as PairingResult.error in the form "code: text". The code is
    stable, for the device to match on; the text can be shown to an operator.

    Telling the cases apart does not help guessing: a token is 256 random
    bits, and an expired or used one is worth nothing.
    """

    def __init__(self, code: str, text: str) -> None:
        super().__init__(f"{code}: {text}")
        self.code = code


async def redeem_pairing_token(session: AsyncSession, raw_token: str) -> tuple[Device, str]:
    # The row lock makes a second redemption of the same token wait here, and
    # then see it as used.
    cred = (
        await session.execute(
            select(DeviceCredential)
            .where(
                DeviceCredential.token_hash == hash_token(raw_token),
                DeviceCredential.kind == CredentialKind.pairing,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()

    now = datetime.now(UTC)
    if cred is None:
        raise PairingError("token_unknown", "This pairing token is not known to HQ.")
    if cred.revoked_at is not None:
        raise PairingError("token_used", "This pairing token was already used or replaced.")
    if cred.expires_at is None or cred.expires_at < now:
        raise PairingError("token_expired", "This pairing token has expired.")

    device = await session.get(Device, cred.device_id, with_for_update=True)
    if device is None or device.pairing_state != PairingState.pending:
        raise PairingError("device_not_pairable", "This device is not waiting to be paired.")

    # Uses up the token, and drops any credential from an earlier pairing.
    await session.execute(
        update(DeviceCredential)
        .where(DeviceCredential.device_id == device.id, DeviceCredential.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    long_lived_raw = generate_token()
    session.add(
        DeviceCredential(
            device_id=device.id,
            kind=CredentialKind.long_lived,
            token_hash=hash_token(long_lived_raw),
        )
    )
    device.pairing_state = PairingState.authorized
    await session.flush()
    return device, long_lived_raw


async def validate_long_lived_credential(
    session: AsyncSession, device_id: str, raw_token: str
) -> tuple[Device, DeviceCredential] | None:
    """Returns the device and its credential if both are live, else None."""
    try:
        device_uuid = uuid.UUID(device_id)
    except ValueError:
        return None
    row = (
        await session.execute(
            select(Device, DeviceCredential)
            .join(DeviceCredential, DeviceCredential.device_id == Device.id)
            .where(
                Device.id == device_uuid,
                Device.pairing_state == PairingState.authorized,
                DeviceCredential.token_hash == hash_token(raw_token),
                DeviceCredential.kind == CredentialKind.long_lived,
                DeviceCredential.revoked_at.is_(None),
            )
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


async def still_authorized(
    session: AsyncSession, device_id: uuid.UUID, credential_id: uuid.UUID
) -> Device | None:
    """The device, if the credential its connection was opened with still
    counts. Checked for every frame, so a revoke, disable, rotate or delete
    also cuts off a connected device."""
    return (
        await session.execute(
            select(Device)
            .join(DeviceCredential, DeviceCredential.device_id == Device.id)
            .where(
                Device.id == device_id,
                Device.pairing_state == PairingState.authorized,
                DeviceCredential.id == credential_id,
                DeviceCredential.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
