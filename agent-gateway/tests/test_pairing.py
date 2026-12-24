import asyncio
import base64
import time

import grpc
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import select

from app.config import get_settings
from app.models.device_credential import DeviceCredential
from app.models.enums import CredentialKind, PairingState
from app.models.fault import Fault
from app.services.credentials import hash_token
from gateway.config import GatewaySettings
from zionhq.agent_pb2 import AgentFrame, Heartbeat, PairingHandshake
from zionhq.agent_pb2_grpc import AgentLinkStub
from tests.factories import (
    make_authorized_device_with_credential,
    make_pending_device_with_pairing_token,
    make_tenant,
)
from tests.link import Link, fault


async def _pair(stub, token: str):
    async def frames():
        yield AgentFrame(pairing_handshake=PairingHandshake(pairing_token=token))

    async for frame in stub.Connect(frames()):
        return frame
    return None


async def test_valid_pairing_token_issues_credential_and_authorizes_device(
    gateway_stub, db_session
):
    tenant = await make_tenant(db_session)
    device, token = await make_pending_device_with_pairing_token(db_session, tenant)

    response = await _pair(gateway_stub, token)

    assert response.pairing_result.success is True
    assert response.pairing_result.device_id == str(device.id)
    assert response.pairing_result.credential_token

    await db_session.refresh(device)
    assert device.pairing_state == PairingState.authorized


async def test_invalid_pairing_token_is_rejected(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    await make_pending_device_with_pairing_token(db_session, tenant)

    response = await _pair(gateway_stub, "not-a-real-token")

    assert response.pairing_result.success is False


async def test_expired_pairing_token_is_rejected(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    device, token = await make_pending_device_with_pairing_token(db_session, tenant, expired=True)

    response = await _pair(gateway_stub, token)

    assert response.pairing_result.success is False
    await db_session.refresh(device)
    assert device.pairing_state == PairingState.pending


async def test_pairing_token_is_single_use(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    _, token = await make_pending_device_with_pairing_token(db_session, tenant)

    first = await _pair(gateway_stub, token)
    assert first.pairing_result.success is True

    second = await _pair(gateway_stub, token)
    assert second.pairing_result.success is False


async def test_heartbeat_with_valid_credential_marks_device_online(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    device, credential = await make_authorized_device_with_credential(db_session, tenant)

    async def frames():
        yield AgentFrame(
            heartbeat=Heartbeat(
                device_id=str(device.id),
                credential_token=credential,
                sent_at_unix_ms=int(time.time() * 1000),
                agent_version="test",
            )
        )

    got_ack = False
    async for frame in gateway_stub.Connect(frames()):
        if frame.HasField("heartbeat_ack"):
            got_ack = True

    assert got_ack
    await db_session.refresh(device)
    assert device.online is True
    assert device.last_seen_at is not None


async def test_heartbeat_with_invalid_credential_is_rejected(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    device, _real_credential = await make_authorized_device_with_credential(db_session, tenant)

    async def frames():
        yield AgentFrame(
            heartbeat=Heartbeat(
                device_id=str(device.id),
                credential_token="wrong-token",
                sent_at_unix_ms=int(time.time() * 1000),
            )
        )

    with pytest.raises(grpc.aio.AioRpcError) as exc_info:
        async for _ in gateway_stub.Connect(frames()):
            pass
    assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED


async def test_disabled_device_heartbeat_is_rejected(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    device, credential = await make_authorized_device_with_credential(db_session, tenant)
    device.pairing_state = PairingState.disabled
    await db_session.commit()

    async def frames():
        yield AgentFrame(
            heartbeat=Heartbeat(
                device_id=str(device.id),
                credential_token=credential,
                sent_at_unix_ms=int(time.time() * 1000),
            )
        )

    with pytest.raises(grpc.aio.AioRpcError) as exc_info:
        async for _ in gateway_stub.Connect(frames()):
            pass
    assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED


async def test_expired_used_and_unknown_tokens_have_distinct_errors(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    device, token = await make_pending_device_with_pairing_token(db_session, tenant, expired=True)

    async def error(raw: str) -> str:
        return (await _pair(gateway_stub, raw)).pairing_result.error.split(":")[0]

    assert await error(token) == "token_expired"
    assert await error("nonsense") == "token_unknown"
    cred = (await db_session.execute(select(DeviceCredential))).scalar_one()
    cred.revoked_at = cred.expires_at
    await db_session.commit()
    assert await error(token) == "token_used"


async def test_token_used_by_many_at_once_pairs_one(gateway_stub, db_session):
    tenant = await make_tenant(db_session)
    device, token = await make_pending_device_with_pairing_token(db_session, tenant)
    results = [
        r.pairing_result
        for r in await asyncio.gather(*(_pair(gateway_stub, token) for _ in range(8)))
    ]
    [winner] = [r for r in results if r.success]
    assert {r.error.split(":")[0] for r in results if not r.success} == {"token_used"}

    live = (
        await db_session.execute(
            select(DeviceCredential).where(DeviceCredential.revoked_at.is_(None))
        )
    ).scalars().all()
    assert [(c.kind, c.token_hash) for c in live] == [
        (CredentialKind.long_lived, hash_token(winner.credential_token))
    ]


async def test_pairing_returns_the_config_signing_key(start_gateway, db_session, tmp_path):
    public = Ed25519PrivateKey.generate().public_key()
    pem = tmp_path / "signing.pub"
    pem.write_bytes(public.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    raw = public.public_bytes_raw()
    encoded = base64.b64encode(raw).decode()
    assert GatewaySettings(config_signing_public_key=encoded).config_signing_public_key_bytes == raw
    with pytest.raises(ValueError):
        _ = GatewaySettings(config_signing_public_key="AAAA").config_signing_public_key_bytes

    gateway = await start_gateway(config_signing_public_key_file=str(pem))
    tenant = await make_tenant(db_session)
    _, token = await make_pending_device_with_pairing_token(db_session, tenant)
    async with grpc.aio.insecure_channel(f"127.0.0.1:{gateway.port}") as channel:
        result = (await _pair(AgentLinkStub(channel), token)).pairing_result
    assert result.config_signing_public_key == raw


@pytest.mark.parametrize("how", ["disable", "rotate", "delete"])
async def test_connected_device_is_cut_off(gateway, device, db_session, how):
    async with Link(gateway.port, device.id, device.credential) as link:
        if how == "delete":
            await db_session.delete(device)
        elif how == "disable":
            device.pairing_state = PairingState.disabled
        else:
            cred = (await db_session.execute(select(DeviceCredential))).scalar_one()
            cred.revoked_at = cred.created_at
        await db_session.commit()
        assert await link.ended() == grpc.StatusCode.UNAUTHENTICATED
    if how != "delete":
        await db_session.refresh(device)
        assert device.online is False


async def test_frame_after_revoke_is_not_stored(start_gateway, device, db_session):
    gateway = await start_gateway(poll_interval_s=60)  # only the per-frame check
    async with Link(gateway.port, device.id, device.credential) as link:
        device.pairing_state = PairingState.revoked
        await db_session.commit()
        await link.send(1, fault_event=fault())
        assert await link.ended() == grpc.StatusCode.UNAUTHENTICATED
    assert (await db_session.execute(select(Fault))).first() is None


async def test_heartbeat_interval_and_every_heartbeat_answered(gateway, device):
    async with Link(gateway.port, device.id, device.credential) as link:
        await link.send(
            heartbeat=Heartbeat(device_id=str(device.id), credential_token=device.credential)
        )
        ack = (await link.recv()).heartbeat_ack
        assert ack.next_heartbeat_interval_s == get_settings().heartbeat_interval_s == 30
        await link.send(heartbeat=Heartbeat(device_id=str(device.id), credential_token="other"))
        assert await link.ended() == grpc.StatusCode.UNAUTHENTICATED


async def test_device_id_that_is_not_a_uuid_is_refused(gateway_stub):
    async def frames():
        yield AgentFrame(heartbeat=Heartbeat(device_id="x", credential_token="y"))

    with pytest.raises(grpc.aio.AioRpcError) as exc_info:
        async for _ in gateway_stub.Connect(frames()):
            pass
    assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED
