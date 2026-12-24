"""The outside half of smoke.sh: a browser's sign-in, then a device."""

import asyncio
import contextlib
import hashlib
import html
import io
import json
import os
import re
import ssl
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import grpc
import httpx

sys.path.insert(0, "/app/api/tests")
from swu_factory import make_swu  # noqa: E402
from test_client import client as test_client  # noqa: E402

from zionhq.agent_pb2 import AgentFrame, Heartbeat, LogUploadRequest  # noqa: E402
from zionhq.agent_pb2_grpc import AgentLinkStub  # noqa: E402

WEB = os.environ["ZIONHQ_PUBLIC_URL"]
STORAGE = os.environ["ZIONHQ_S3_PUBLIC_ENDPOINT_URL"]
GATEWAY = f"localhost:{os.environ['ZIONHQ_GATEWAY_PORT']}"
EMAIL = os.environ["ZIONHQ_ADMIN_EMAIL"]
CA = Path("/ca.crt").read_bytes()
STATE = Path("/state/state.json")
TLS = grpc.ssl_channel_credentials(root_certificates=CA)


def check(ok: bool, what: str) -> None:
    if not ok:
        raise SystemExit(f"FAILED: {what}")
    print(f"ok: {what}", flush=True)


def form_action(page: httpx.Response) -> str:
    match = re.search(r'<form[^>]*\baction="([^"]+)"', page.text)
    if not match:
        raise SystemExit(f"FAILED: no form on {page.url} ({page.status_code})")
    return html.unescape(match.group(1))


async def sign_in(browser: httpx.AsyncClient) -> None:
    """Follows the pages like a browser, including the forced password change."""
    page = await browser.get(f"{WEB}/")
    check(page.status_code == 200 and 'id="app"' in page.text, "web app is served over HTTPS")
    check((await browser.get(f"{WEB}/api/auth/me")).status_code == 401, "API needs a sign-in")
    for path in ("/idp/admin/", "/idp/realms/master/", "/idp/metrics"):
        check((await browser.get(WEB + path)).status_code == 404, f"{path} is not public")

    login = await browser.get(f"{WEB}/api/auth/login")
    check("secure" in login.headers["set-cookie"].lower(), "sign-in cookie is Secure")
    page = await browser.get(login.json()["authorization_url"])
    page = await browser.post(
        form_action(page),
        data={"username": EMAIL, "password": os.environ["ZIONHQ_ADMIN_INITIAL_PASSWORD"]},
        follow_redirects=True,
    )
    check("password-new" in page.text, "first sign-in asks for a new password")
    new_password = os.urandom(16).hex()
    page = await browser.post(
        form_action(page), data={"password-new": new_password, "password-confirm": new_password}
    )
    back = page.headers.get("location", "")
    check(back.startswith(f"{WEB}/auth/callback?"), "identity provider returns to the web app")
    query = parse_qs(urlsplit(back).query)
    done = await browser.post(
        f"{WEB}/api/auth/callback", params={"code": query["code"][0], "state": query["state"][0]}
    )
    check(done.status_code == 200, f"HQ accepts the sign-in ({done.status_code})")
    me = (await browser.get(f"{WEB}/api/auth/me")).json()
    check(me["email"] == EMAIL and me["role"] == "admin", "signed in as the first administrator")


async def pair(token: str) -> tuple[str, str]:
    """Runs the repo's test client, which prints what the device would store."""
    out = io.StringIO()
    # It has no TLS option; give it the channel a real device would open.
    plain = grpc.aio.insecure_channel
    grpc.aio.insecure_channel = lambda target: grpc.aio.secure_channel(target, TLS)
    try:
        with contextlib.redirect_stdout(out):
            await asyncio.wait_for(test_client.pair(GATEWAY, token), 20)
    finally:
        grpc.aio.insecure_channel = plain
    values = dict(line.split("=", 1) for line in out.getvalue().splitlines())
    return values["device_id"], values["credential_token"]


async def refuses_plaintext() -> bool:
    async with grpc.aio.insecure_channel(GATEWAY) as channel:
        try:
            await asyncio.wait_for(channel.channel_ready(), 3)
        except TimeoutError:
            return True
    return False


async def iter_queue(queue: asyncio.Queue):
    while True:
        yield await queue.get()


async def next_frame(stream, field: str):
    async for frame in stream:
        if frame.HasField(field):
            return getattr(frame, field)
    raise SystemExit(f"FAILED: the gateway closed the stream before {field}")


async def upload_artifact(browser: httpx.AsyncClient, uploader: httpx.AsyncClient) -> None:
    """HQ itself reads, copies and deletes the object, with its limited key."""
    package = make_swu("9.9.9-smoke")
    created = await browser.post(f"{WEB}/api/artifacts", json={
        "version": "9.9.9-smoke", "board": "kv260", "filename": "smoke.swu",
        "size_bytes": len(package), "sha256": hashlib.sha256(package).hexdigest(),
    })
    check(created.status_code == 201, f"update package registered ({created.status_code})")
    url = f"{WEB}/api/artifacts/{created.json()['artifact']['id']}"
    put = await uploader.put(created.json()["upload_url"], content=package)
    done = await browser.post(f"{url}/complete")
    check((put.status_code, done.status_code) == (200, 202), "update package uploaded")
    for _ in range(30):
        artifact = (await browser.get(f"{WEB}/api/artifacts")).json()["items"][0]
        if artifact["state"] != "verifying":
            break
        await asyncio.sleep(1)
    check(artifact["state"] == "ready", f"HQ verified the update package ({artifact['state']})")


async def first_use(context: ssl.SSLContext) -> None:
    async with (
        httpx.AsyncClient(verify=context, timeout=30) as browser,
        httpx.AsyncClient(verify=context, timeout=30) as device_http,
    ):
        await sign_in(browser)

        created = await browser.post(f"{WEB}/api/devices", json={"name": "smoke"})
        check(created.status_code == 201, "pairing token created through the API")
        check(await refuses_plaintext(), "gateway refuses plaintext")
        device_id, credential = await pair(created.json()["pairing_token"])
        check(device_id == created.json()["device"]["id"], "test client paired over TLS")

        frames: asyncio.Queue = asyncio.Queue()
        await frames.put(AgentFrame(heartbeat=Heartbeat(
            device_id=device_id, credential_token=credential,
            sent_at_unix_ms=int(time.time() * 1000), agent_version="smoke",
        )))
        async with grpc.aio.secure_channel(GATEWAY, TLS) as channel:
            stream = AgentLinkStub(channel).Connect(iter_queue(frames), timeout=60)
            await next_frame(stream, "heartbeat_ack")
            shown = (await browser.get(f"{WEB}/api/devices/{device_id}")).json()
            check(shown["online"] is True, "device shows online")

            now = int(time.time() * 1000)
            await frames.put(AgentFrame(log_upload_request=LogUploadRequest(
                kind=LogUploadRequest.LOG_BUNDLE, request_ref="smoke-1", size_bytes_estimate=5,
                time_range_start_unix_ms=now - 1000, time_range_end_unix_ms=now,
            )))
            url = (await next_frame(stream, "signed_upload_url")).upload_url

        check(url.startswith(f"{STORAGE}/"), "upload URL uses the public address")
        body = os.urandom(3_000_000)
        put = await device_http.put(url, content=body)
        check(put.status_code == 200, f"upload through the public URL ({put.status_code})")
        bundles = (await browser.get(f"{WEB}/api/devices/{device_id}/logs")).json()["items"]
        link = await browser.get(
            f"{WEB}/api/devices/{device_id}/logs/{bundles[0]['id']}/download"
        )
        got = await device_http.get(link.json()["download_url"])
        check(got.content == body, "download returns the same bytes")
        bare = await device_http.get(url.split("?")[0])
        check(bare.status_code == 403, "object is not readable without a signature")

        await upload_artifact(browser, device_http)

        STATE.write_text(json.dumps({
            "session": browser.cookies["zionhq_session"], "device": device_id,
            "bundle": bundles[0]["id"], "sha256": hashlib.sha256(body).hexdigest(),
        }))


async def later(context: ssl.SSLContext, step: str) -> None:
    state = json.loads(STATE.read_text())
    async with httpx.AsyncClient(
        verify=context, timeout=30, cookies={"zionhq_session": state["session"]}
    ) as browser:
        if step == "add-device":
            made = await browser.post(f"{WEB}/api/devices", json={"name": "after backup"})
            check(made.status_code == 201, "device added after the backup")
            return
        devices = (await browser.get(f"{WEB}/api/devices")).json()["items"]
        check([d["id"] for d in devices] == [state["device"]], "restore brings back the database")
        link = await browser.get(
            f"{WEB}/api/devices/{state['device']}/logs/{state['bundle']}/download"
        )
        got = await browser.get(link.json()["download_url"])
        check(hashlib.sha256(got.content).hexdigest() == state["sha256"], "and the stored file")


async def main(step: str) -> None:
    context = ssl.create_default_context(cadata=CA.decode())
    if step == "first-use":
        await first_use(context)
    else:
        await later(context, step)


asyncio.run(main(sys.argv[1]))
