import os
from functools import lru_cache
from typing import Literal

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
    # means plaintext, which only dev and test accept.
    tls_cert_file: str = ""
    tls_key_file: str = ""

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
        if problems:
            raise ValueError("refusing to start:\n  - " + "\n  - ".join(problems))
        return self


@lru_cache
def get_gateway_settings() -> GatewaySettings:
    # The gateway also uses the shared settings (database, storage), so it
    # refuses to start on the same problems as the API.
    get_settings()
    return GatewaySettings()
