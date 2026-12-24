import base64
import os
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Literal

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import get_settings


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ZIONHQ_GATEWAY_", extra="ignore")

    env: Literal["dev", "test", "production"] = Field(default="dev", validation_alias="ZIONHQ_ENV")

    grpc_port: int = 50051
    # Stale-connection sweep cadence -- independent of the heartbeat interval
    # itself (app.config.Settings.heartbeat_interval_s), which devices use to
    # decide how often to send heartbeats.
    sweep_interval_s: int = 10
    # PEM certificate chain and private key for the device port. Both empty
    # means plaintext, which only dev accepts.
    tls_cert_file: str = ""
    tls_key_file: str = ""

    # Ed25519 public key that verifies ConfigPush, given to each device at
    # pairing: PEM, or base64 of the 32 raw bytes, directly or as a file. The
    # private half (ZIONHQ_CONFIG_SIGNING_KEY) belongs to the API only.
    config_signing_public_key: str = ""
    config_signing_public_key_file: str = ""

    # Limits on what one connection may do.
    first_frame_timeout_s: float = 10
    max_frame_bytes: int = 4 * 1024 * 1024
    # Above this rate the gateway reads more slowly; it does not disconnect,
    # so a device emptying a full spool only takes longer.
    frames_per_s: float = 200
    frame_burst: int = 400
    max_streams: int = 10_000

    # Delivery of pending_command and config_push rows.
    poll_interval_s: float = 1
    command_resend_s: int = 60
    config_resend_s: int = 300
    download_url_ttl_s: int = 6 * 60 * 60

    # How long a (device, spool_epoch, seq) is remembered after the device
    # has moved past it.
    receipt_retention_days: int = 7

    @cached_property
    def config_signing_public_key_bytes(self) -> bytes:
        """32 raw bytes, or empty if no key is set. Raises ValueError."""
        text = self.config_signing_public_key.strip()
        if not text and self.config_signing_public_key_file:
            text = Path(self.config_signing_public_key_file).read_text().strip()
        if not text:
            return b""
        if text.startswith("-----BEGIN"):
            key = load_pem_public_key(text.encode())
            if not isinstance(key, Ed25519PublicKey):
                raise ValueError("the config signing public key is not an Ed25519 key")
            return key.public_bytes_raw()
        raw = base64.b64decode(text, validate=True)
        if len(raw) != 32:
            raise ValueError("the config signing public key is not 32 bytes")
        return raw

    @model_validator(mode="after")
    def _check_tls(self) -> "GatewaySettings":
        files = {
            "ZIONHQ_GATEWAY_TLS_CERT_FILE": self.tls_cert_file,
            "ZIONHQ_GATEWAY_TLS_KEY_FILE": self.tls_key_file,
        }
        problems = []
        if any(files.values()) or self.env == "production":
            for name, path in files.items():
                if not path:
                    problems.append(f"{name} is not set: the gateway would serve plaintext")
                elif not (os.path.isfile(path) and os.access(path, os.R_OK)):
                    problems.append(f"{name}: cannot read {path}")
        if self.env == "production" and not (
            self.config_signing_public_key or self.config_signing_public_key_file
        ):
            problems.append(
                "ZIONHQ_GATEWAY_CONFIG_SIGNING_PUBLIC_KEY_FILE is not set: devices get this key "
                "only at pairing, and could never be sent settings"
            )
        if problems:
            raise ValueError("refusing to start:\n  - " + "\n  - ".join(problems))
        return self


@lru_cache
def get_gateway_settings() -> GatewaySettings:
    # The gateway also uses the shared settings (database, storage), so it
    # refuses to start on the same problems as the API.
    get_settings()
    return GatewaySettings()
