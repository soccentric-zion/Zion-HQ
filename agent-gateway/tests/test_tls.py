"""The device port speaks TLS only (G21)."""

import ssl
from contextlib import asynccontextmanager

import grpc
import pytest

from gateway.config import GatewaySettings
from gateway.server import build_server
from tests.certs import TestCA
from zionhq.agent_pb2 import AgentFrame, PairingHandshake
from zionhq.agent_pb2_grpc import AgentLinkStub


@asynccontextmanager
async def running(cert_file: str, key_file: str):
    settings = GatewaySettings(tls_cert_file=cert_file, tls_key_file=key_file)
    server, port = build_server(settings, "127.0.0.1:0")
    await server.start()
    try:
        yield port
    finally:
        await server.stop(None)


async def _pair(channel) -> bool:
    """True if the gateway answered at all (the token itself is unknown)."""

    async def frames():
        yield AgentFrame(pairing_handshake=PairingHandshake(pairing_token="unknown"))

    async with channel:
        async for frame in AgentLinkStub(channel).Connect(frames(), timeout=10):
            return frame.HasField("pairing_result")
    return False


def _secure(port: int, ca: TestCA):
    return grpc.aio.secure_channel(f"localhost:{port}", grpc.ssl_channel_credentials(ca.pem))


async def test_client_that_trusts_the_ca_connects(tmp_path):
    ca = TestCA()
    async with running(*ca.issue(tmp_path)) as port:
        assert await _pair(_secure(port, ca))


async def test_plaintext_wrong_ca_and_wrong_name_are_refused(tmp_path):
    ca = TestCA()
    async with running(*ca.issue(tmp_path)) as port:
        for channel in (grpc.aio.insecure_channel(f"localhost:{port}"), _secure(port, TestCA())):
            with pytest.raises(grpc.aio.AioRpcError) as err:
                await _pair(channel)
            assert err.value.code() == grpc.StatusCode.UNAVAILABLE

    async with running(*ca.issue(tmp_path, host="other.example")) as port:
        with pytest.raises(grpc.aio.AioRpcError) as err:
            await _pair(_secure(port, ca))
        assert err.value.code() == grpc.StatusCode.UNAVAILABLE


async def test_renewed_certificate_is_used_without_restart(tmp_path):
    old, new = TestCA("old"), TestCA("new")
    async with running(*old.issue(tmp_path)) as port:
        assert await _pair(_secure(port, old))
        new.issue(tmp_path)
        assert await _pair(_secure(port, new))
        (tmp_path / "gateway.crt").write_text("damaged")
        assert await _pair(_secure(port, new))  # keeps the last good one


def test_key_of_another_certificate_is_refused_at_startup(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    cert, _ = TestCA().issue(tmp_path / "a")
    _, key = TestCA().issue(tmp_path / "b")
    with pytest.raises(ssl.SSLError):
        build_server(GatewaySettings(tls_cert_file=cert, tls_key_file=key), "127.0.0.1:0")


def test_test_environment_also_needs_tls(monkeypatch):
    monkeypatch.setenv("ZIONHQ_ENV", "test")
    with pytest.raises(RuntimeError, match="refusing to start without TLS"):
        build_server(GatewaySettings(), "127.0.0.1:0")


def test_plaintext_is_refused_in_production(monkeypatch):
    monkeypatch.setenv("ZIONHQ_ENV", "production")
    with pytest.raises(ValueError, match="ZIONHQ_GATEWAY_TLS_CERT_FILE"):
        GatewaySettings()
