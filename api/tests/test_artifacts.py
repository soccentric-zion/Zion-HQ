"""Against real object storage (ZIONHQ_S3_ENDPOINT_URL)."""

import asyncio
import hashlib

import httpx
import pytest
from sqlalchemy import select

from app.models.enums import ArtifactState, UserRole
from app.models.update import UpdateArtifact
from app.services import object_store
from app.workers.artifacts import verify_next
from tests.factories import login_as, make_tenant, make_user
from tests.swu_factory import make_swu


async def _login(db_session, client, role=UserRole.admin):
    tenant = await make_tenant(db_session)
    login_as(client, await make_user(db_session, tenant, role))
    await db_session.commit()


def _body(data: bytes, version="1.2.0", **extra):
    return {
        "version": version,
        "board": "kv260",
        "filename": "kv260-1.2.0.swu",
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        **extra,
    }


async def _upload(client, data: bytes, **extra) -> tuple[str, str]:
    resp = await client.post("/artifacts", json=_body(data, **extra))
    assert resp.status_code == 201, resp.text
    url = resp.json()["upload_url"]
    async with httpx.AsyncClient() as http:
        assert (await http.put(url, content=data)).status_code == 200
    return resp.json()["artifact"]["id"], url


async def _state(db_session, artifact_id):
    db_session.expire_all()
    return (
        await db_session.scalars(select(UpdateArtifact).where(UpdateArtifact.id == artifact_id))
    ).one()


async def test_upload_is_verified_then_out_of_the_uploaders_reach(client, db_session):
    await _login(db_session, client)
    data = make_swu("1.2.0")
    artifact_id, url = await _upload(client, data)
    assert (await client.post(f"/artifacts/{artifact_id}/complete")).json()["state"] == "verifying"
    assert await verify_next() is True
    row = await _state(db_session, artifact_id)
    assert row.state is ArtifactState.ready, row.error

    # The upload URL is still valid, but writes somewhere else.
    async with httpx.AsyncClient() as http:
        await http.put(url, content=b"evil")
    assert b"".join(object_store.chunks(row.storage_url)) == data


@pytest.mark.parametrize(
    ("data", "extra", "error"),
    [
        (make_swu("1.2.0"), {"sha256": "0" * 64}, "SHA-256"),
        (make_swu("1.1.9"), {}, "1.1.9"),
        (make_swu("1.2.0", signed=False), {}, "not signed"),
        (b"not a package at all" * 50, {}, "cpio"),
        (make_swu("1.2.0")[:150], {}, "cut off"),
    ],
)
async def test_bad_files_are_rejected_and_removed(client, db_session, data, extra, error):
    await _login(db_session, client)
    artifact_id, _ = await _upload(client, data, **extra)
    await client.post(f"/artifacts/{artifact_id}/complete")
    await verify_next()
    row = await _state(db_session, artifact_id)
    assert row.state is ArtifactState.rejected
    assert error in row.error
    assert object_store.size(f"artifact/{row.tenant_id}/{row.id}.swu") is None


async def test_complete_needs_the_whole_file(client, db_session):
    await _login(db_session, client)
    data = make_swu("1.2.0")
    resp = await client.post("/artifacts", json=_body(data))
    artifact_id = resp.json()["artifact"]["id"]
    assert (await client.post(f"/artifacts/{artifact_id}/complete")).status_code == 409
    async with httpx.AsyncClient() as http:
        await http.put(resp.json()["upload_url"], content=data[:-1])
    resp = await client.post(f"/artifacts/{artifact_id}/complete")
    assert resp.status_code == 409
    assert "bytes" in resp.json()["detail"]


async def test_replicas_do_not_verify_the_same_artifact(client, db_session, monkeypatch):
    await _login(db_session, client)
    artifact_id, _ = await _upload(client, make_swu("1.2.0"))
    await client.post(f"/artifacts/{artifact_id}/complete")
    copies = []
    real = object_store.copy
    monkeypatch.setattr(object_store, "copy", lambda *a: (copies.append(a), real(*a)))
    assert sorted(await asyncio.gather(*(verify_next() for _ in range(4)))) == [
        False, False, False, True,
    ]  # fmt: skip
    assert len(copies) == 1


async def test_duplicate_version_conflicts_until_deleted(client, db_session):
    await _login(db_session, client)
    body = _body(make_swu("1.2.0"))
    artifact_id = (await client.post("/artifacts", json=body)).json()["artifact"]["id"]
    assert (await client.post("/artifacts", json=body)).status_code == 409
    assert (await client.post("/artifacts", json={**body, "board": "kr260"})).status_code == 201
    assert (await client.delete(f"/artifacts/{artifact_id}")).status_code == 204
    assert (await client.post("/artifacts", json=body)).status_code == 201


@pytest.mark.parametrize(
    "bad",
    [
        {"board": "rpi5"},
        {"sha256": "xyz"},
        {"filename": "../x.swu"},
        {"filename": "x.exe"},
        {"size_bytes": 0},
        {"size_bytes": 5 * 1024**3},
        {"version": "1 2"},
    ],
)
async def test_bad_metadata_is_refused(client, db_session, bad):
    await _login(db_session, client)
    resp = await client.post("/artifacts", json={**_body(make_swu("1.2.0")), **bad})
    assert resp.status_code == 422


async def test_other_tenants_see_nothing(client, db_session):
    await _login(db_session, client)
    created = await client.post("/artifacts", json=_body(make_swu("1.2.0")))
    artifact_id = created.json()["artifact"]["id"]
    await _login(db_session, client)
    assert (await client.get("/artifacts")).json()["items"] == []
    assert (await client.delete(f"/artifacts/{artifact_id}")).status_code == 404
    assert (await client.post(f"/artifacts/{artifact_id}/complete")).status_code == 404
