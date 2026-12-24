import asyncio
import base64

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from sqlalchemy import select
from zionhq.agent_pb2 import ConfigPayload

from app.config import get_settings
from app.models.audit_log import AuditLog
from app.models.config_push import ConfigPush
from app.models.device import Device
from app.models.enums import ConfigPushStatus, PairingState, UserRole
from app.services import config_signing
from tests.factories import login_as, make_tenant, make_user


def _pem(key) -> str:
    return key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode()


def _use_key(monkeypatch, *, value: str = "", file: str = "") -> None:
    monkeypatch.setenv("ZIONHQ_CONFIG_SIGNING_KEY", value)
    monkeypatch.setenv("ZIONHQ_CONFIG_SIGNING_KEY_FILE", file)
    get_settings.cache_clear()
    config_signing._private_key.cache_clear()


@pytest.fixture(autouse=True)
def signing_key(monkeypatch, tmp_path):
    key = Ed25519PrivateKey.generate()
    path = tmp_path / "signing.pem"
    path.write_text(_pem(key))
    _use_key(monkeypatch, file=str(path))
    yield key
    monkeypatch.undo()
    get_settings.cache_clear()
    config_signing._private_key.cache_clear()


async def _setup(db_session, client, role=UserRole.admin, **device):
    tenant = await make_tenant(db_session)
    user = await make_user(db_session, tenant, role)
    device = Device(
        tenant_id=tenant.id, name="kv", **{"pairing_state": PairingState.authorized, **device}
    )
    db_session.add(device)
    await db_session.commit()
    login_as(client, user)
    return device


def _body(base=0, **documents):
    return {"base_revision": base, "documents": documents}


async def _pushes(db_session):
    db_session.expire_all()
    return (await db_session.scalars(select(ConfigPush).order_by(ConfigPush.revision))).all()


async def test_push_is_signed_over_the_exact_payload(client, db_session, signing_key):
    device_id = (await _setup(db_session, client)).id
    resp = await client.post(
        f"/devices/{device_id}/config", json=_body(telemetry="interval_s: 5\n")
    )
    assert resp.status_code == 202, resp.text
    assert resp.json()["revision"] == 1
    assert resp.json()["status"] == "pending"

    (push,) = await _pushes(db_session)
    # The key a device gets at pairing must verify what the gateway sends.
    pairing_key = Ed25519PublicKey.from_public_bytes(config_signing.public_key_bytes())
    pairing_key.verify(push.signature, push.payload)
    payload = ConfigPayload.FromString(push.payload)
    assert payload.device_id == str(device_id)
    assert payload.revision == 1
    assert dict(payload.daemon_yaml) == {"telemetry": "interval_s: 5\n"}


async def test_revision_passes_the_one_the_device_reports(client, db_session):
    device = await _setup(db_session, client, config_revision=41)
    resp = await client.post(f"/devices/{device.id}/config", json=_body(ota="a: 1"))
    assert resp.json()["revision"] == 42


async def test_unanswered_documents_travel_with_the_next_revision(client, db_session):
    device = await _setup(db_session, client)
    url = f"/devices/{device.id}/config"
    await client.post(url, json=_body(networkd="a: 1", ota="b: 1"))
    resp = await client.post(url, json=_body(1, ota="b: 2"))
    assert resp.json()["daemons"] == ["networkd", "ota"]
    first, second = await _pushes(db_session)
    assert first.status is ConfigPushStatus.superseded
    assert dict(ConfigPayload.FromString(second.payload).daemon_yaml) == {
        "networkd": "a: 1",
        "ota": "b: 2",
    }

    second.status = ConfigPushStatus.applied
    await db_session.commit()
    resp = await client.post(url, json=_body(2, telemetry="c: 1"))
    assert resp.json()["daemons"] == ["telemetry"]
    # The applied result is history, not something a newer push rewrites.
    assert (await _pushes(db_session))[1].status is ConfigPushStatus.applied


async def test_stale_editor_gets_a_conflict(client, db_session):
    device = await _setup(db_session, client)
    url = f"/devices/{device.id}/config"
    assert (await client.post(url, json=_body(ota="a: 1"))).status_code == 202
    assert (await client.post(url, json=_body(ota="a: 2"))).status_code == 409


async def test_concurrent_pushes_make_one_revision(client, db_session):
    device = await _setup(db_session, client)
    url = f"/devices/{device.id}/config"
    codes = [
        r.status_code
        for r in await asyncio.gather(
            *(client.post(url, json=_body(ota=f"a: {i}")) for i in range(5))
        )
    ]
    assert sorted(codes) == [202, 409, 409, 409, 409]
    assert [p.revision for p in await _pushes(db_session)] == [1]


@pytest.mark.parametrize(
    ("daemon", "text"),
    [
        ("sshd", "a: 1"),
        ("ota", "a: [1"),
        ("ota", "- just\n- a list"),
        ("ota", ""),
        ("ota", "a: &x [1]\nb: *x"),
        ("ota", "[" * 5000),
        ("ota", "a: " + "x" * (128 * 1024)),
        ("ota", "a: !!python/object/apply:os.system ['true']"),
    ],
)
async def test_bad_documents_are_refused(client, db_session, daemon, text):
    device = await _setup(db_session, client)
    resp = await client.post(f"/devices/{device.id}/config", json=_body(**{daemon: text}))
    assert resp.status_code == 422
    assert await _pushes(db_session) == []


async def test_history_shows_the_report_but_no_documents(client, db_session):
    device = await _setup(db_session, client, config_revision=0)
    url = f"/devices/{device.id}/config"
    await client.post(url, json=_body(networkd="psk: hunter2hunter2"))
    (push,) = await _pushes(db_session)
    push.status = ConfigPushStatus.partial
    push.kept_local_paths = ["networkd.dns"]
    push.error = "kept"
    await db_session.commit()
    resp = await client.get(url)
    (item,) = resp.json()["items"]
    assert item["status"] == "partial"
    assert item["kept_local_paths"] == ["networkd.dns"]
    assert item["error"] == "kept"
    assert "hunter2" not in resp.text

    docs = (await client.get(f"{url}/documents")).json()
    assert docs["documents"]["networkd"] == {
        "revision": 1,
        "status": "partial",
        "yaml": "psk: hunter2hunter2",
    }
    (entry,) = (await db_session.scalars(select(AuditLog))).all()
    assert entry.payload == {"revision": 1, "daemons": ["networkd"]}


@pytest.mark.parametrize("role", [UserRole.viewer, UserRole.operator])
async def test_only_admins_send_or_read_documents(client, db_session, role):
    device = await _setup(db_session, client, role)
    url = f"/devices/{device.id}/config"
    assert (await client.post(url, json=_body(ota="a: 1"))).status_code == 403
    assert (await client.get(f"{url}/documents")).status_code == 403
    assert (await client.get(url)).status_code == 200


async def test_unpaired_device_is_refused(client, db_session):
    device = await _setup(db_session, client, pairing_state=PairingState.pending)
    resp = await client.post(f"/devices/{device.id}/config", json=_body(ota="a: 1"))
    assert resp.status_code == 409


async def test_public_key_endpoint(client, db_session, signing_key):
    await _setup(db_session, client, UserRole.viewer)
    body = (await client.get("/config-signing-key")).json()
    assert base64.b64decode(body["public_key"]) == signing_key.public_key().public_bytes_raw()


async def test_missing_key_is_an_error_not_an_unsigned_push(client, db_session, monkeypatch):
    device = await _setup(db_session, client)
    _use_key(monkeypatch)
    resp = await client.post(f"/devices/{device.id}/config", json=_body(ota="a: 1"))
    assert resp.status_code == 503
    assert await _pushes(db_session) == []
    assert (await client.get("/config-signing-key")).status_code == 503


def test_raw_base64_key_is_accepted(monkeypatch):
    key = Ed25519PrivateKey.generate()
    _use_key(monkeypatch, value=base64.b64encode(key.private_bytes_raw()).decode())
    assert config_signing.public_key_bytes() == key.public_key().public_bytes_raw()


@pytest.mark.parametrize("bad", ["not a key", base64.b64encode(b"short").decode(), "rsa"])
def test_bad_key_error_does_not_leak_it(monkeypatch, bad):
    text = _pem(generate_private_key(65537, 2048)) if bad == "rsa" else bad
    _use_key(monkeypatch, value=text)
    with pytest.raises(config_signing.SigningKeyError) as err:
        config_signing.public_key_bytes()
    assert text not in str(err.value)
    assert text not in repr(get_settings())
