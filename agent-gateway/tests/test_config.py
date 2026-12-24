"""The gateway refuses plaintext and default secrets in production (G28)."""

import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from gateway.config import GatewaySettings

CERT, KEY = "ZIONHQ_GATEWAY_TLS_CERT_FILE", "ZIONHQ_GATEWAY_TLS_KEY_FILE"
SIGNING = "ZIONHQ_GATEWAY_CONFIG_SIGNING_PUBLIC_KEY"


@pytest.fixture
def pem_files(tmp_path):
    cert, key = tmp_path / "gateway.crt", tmp_path / "gateway.key"
    cert.write_text("cert")
    key.write_text("key")
    return str(cert), str(key)


def test_dev_allows_plaintext(monkeypatch):
    monkeypatch.setenv("ZIONHQ_ENV", "dev")
    assert GatewaySettings().tls_cert_file == ""


def test_production_refuses_plaintext(monkeypatch):
    monkeypatch.setenv("ZIONHQ_ENV", "production")
    with pytest.raises(ValidationError) as err:
        GatewaySettings()
    assert CERT in str(err.value) and KEY in str(err.value)


def test_production_accepts_readable_files(monkeypatch, pem_files):
    monkeypatch.setenv("ZIONHQ_ENV", "production")
    monkeypatch.setenv(CERT, pem_files[0])
    monkeypatch.setenv(KEY, pem_files[1])
    with pytest.raises(ValidationError, match=SIGNING):
        GatewaySettings()
    monkeypatch.setenv(SIGNING, "x")
    assert GatewaySettings().tls_key_file == pem_files[1]


@pytest.mark.parametrize("env", ["dev", "production"])
def test_half_configured_or_missing_files_are_refused(monkeypatch, pem_files, env):
    monkeypatch.setenv("ZIONHQ_ENV", env)
    monkeypatch.setenv(CERT, pem_files[0])
    with pytest.raises(ValidationError, match=KEY):
        GatewaySettings()
    monkeypatch.setenv(KEY, pem_files[1] + ".missing")
    with pytest.raises(ValidationError, match="cannot read"):
        GatewaySettings()


def test_gateway_process_does_not_start_with_default_secrets(pem_files):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ZIONHQ_")}
    result = subprocess.run(
        [sys.executable, "-m", "gateway.server"],
        env=env | {"ZIONHQ_ENV": "production", CERT: pem_files[0], KEY: pem_files[1]},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode != 0
    assert "ZIONHQ_SESSION_SECRET_KEY" in result.stderr
