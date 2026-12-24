import json
from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

# Development defaults. Production refuses to start with any of them.
DEV_DB_PASSWORD = "zionhq"
DEV_OIDC_CLIENT_SECRET = "dev-secret-change-me"
DEV_SESSION_SECRET_KEY = "dev-only-change-me-in-every-real-deployment"
DEV_S3_SECRET_KEY = "zionhq-dev-secret"

MIN_SECRET_LENGTH = 16
MIN_SESSION_KEY_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZIONHQ_",
        env_file=".env",
        extra="ignore",
        # A validation error is logged at startup; it must not print secrets.
        hide_input_in_errors=True,
    )

    # Anything but these three is refused, so a typo cannot select dev rules.
    env: Literal["dev", "test", "production"] = "dev"

    # Database. The parts are the same variables docker/docker-compose.yml
    # gives Postgres; the URL is built from them, so a password may hold any
    # character. ZIONHQ_DATABASE_URL overrides them all.
    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str = "zionhq"
    db_password: str = DEV_DB_PASSWORD
    db_name: str = "zionhq"
    database_url: str = ""

    # Where browsers reach the web app, e.g. https://hq.example.com.
    public_url: str = ""

    # OIDC (human auth). Dev default points at the self-hosted Keycloak
    # brought up by infra/docker-compose.yml -- see IMPLEMENTATION_PLAN §1.2:
    # "if no IdP is chosen yet, use a self-hosted option... so Phase 1 isn't
    # blocked on an external vendor decision."
    oidc_issuer: str = "http://localhost:8081/realms/zionhq"
    # Same realm as reached by this service, when it cannot use the public
    # address (docker/docker-compose.yml). Empty: use oidc_issuer.
    oidc_internal_url: str = ""
    oidc_client_id: str = "zionhq-api"
    oidc_client_secret: str = DEV_OIDC_CLIENT_SECRET
    # No static oidc_redirect_uri: it's derived per-request from the
    # browser's actual origin (X-Forwarded-Host, forwarded by Vite's dev
    # proxy) in app/routers/auth.py -- a fixed value breaks the moment the
    # app is reachable at more than one hostname (localhost, LAN IP, mDNS
    # name), which is exactly what the LAN-access setup needs.
    oidc_redirect_fallback_host: str = "localhost:5173"

    # Session JWT issued by the API after OIDC login, stored in an httpOnly cookie.
    session_secret_key: str = DEV_SESSION_SECRET_KEY
    session_algorithm: str = "HS256"
    session_ttl_seconds: int = 60 * 60 * 8
    # Secure flag on every cookie. Unset: on everywhere except dev.
    cookie_secure: bool | None = None

    # Object storage (S3-compatible; MinIO in local dev). The endpoint is how
    # HQ itself reaches storage; the public endpoint is how devices and
    # browsers reach it, and is the host presigned URLs are signed for.
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str = ""
    s3_access_key: str = "zionhq"
    s3_secret_key: str = DEV_S3_SECRET_KEY
    s3_bucket: str = "zionhq"
    s3_region: str = "us-east-1"

    # Redis (arq background jobs).
    redis_url: str = "redis://localhost:6379/0"

    # Presence / heartbeat.
    heartbeat_interval_s: int = 30
    heartbeat_missed_threshold: int = 2  # offline after N missed intervals

    # Days that device reports are kept (app/workers/retention.py). 0: for ever.
    telemetry_retention_days: int = Field(default=90, ge=0)
    health_retention_days: int = Field(default=90, ge=0)
    # Events, cleared device alarms, config and update reports, refused frames.
    event_retention_days: int = Field(default=365, ge=0)

    # Pairing tokens.
    pairing_token_ttl_seconds: int = 15 * 60

    # Ed25519 key that signs config pushes, PEM or 32 base64 bytes, given
    # directly or as a secret file. Devices learn the public half at pairing,
    # so changing it means pairing every device again.
    config_signing_key: SecretStr = SecretStr("")
    config_signing_key_file: str = ""

    # Comma-separated, or a JSON list.
    cors_allow_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        if value.lstrip().startswith("["):
            return json.loads(value)
        return [origin.strip() for origin in value.split(",") if origin.strip()]

    @model_validator(mode="after")
    def _derive_and_check(self) -> "Settings":
        if not self.database_url:
            self.database_url = URL.create(
                "postgresql+asyncpg",
                username=self.db_user,
                password=self.db_password,
                host=self.db_host,
                port=self.db_port,
                database=self.db_name,
            ).render_as_string(hide_password=False)
        if self.cookie_secure is None:
            self.cookie_secure = self.env != "dev"
        if self.env == "production":
            problems = self._production_problems()
            if problems:
                raise ValueError(
                    "refusing to start with ZIONHQ_ENV=production:\n  - " + "\n  - ".join(problems)
                )
        # After the check: production must name the public endpoint itself.
        self.s3_public_endpoint_url = self.s3_public_endpoint_url or self.s3_endpoint_url
        return self

    def _production_problems(self) -> list[str]:
        try:
            db_password = str(make_url(self.database_url).password or "")
        except ArgumentError:
            return ["ZIONHQ_DATABASE_URL is not a valid database URL"]
        problems = [
            secret_problem("ZIONHQ_SESSION_SECRET_KEY", self.session_secret_key,
                           MIN_SESSION_KEY_LENGTH),
            secret_problem("ZIONHQ_OIDC_CLIENT_SECRET", self.oidc_client_secret),
            secret_problem("ZIONHQ_DB_PASSWORD (or ZIONHQ_DATABASE_URL)", db_password),
            secret_problem("ZIONHQ_S3_SECRET_KEY", self.s3_secret_key),
            https_problem("ZIONHQ_PUBLIC_URL", self.public_url),
            https_problem("ZIONHQ_OIDC_ISSUER", self.oidc_issuer),
            https_problem("ZIONHQ_S3_PUBLIC_ENDPOINT_URL", self.s3_public_endpoint_url),
        ]
        problems += [
            https_problem("ZIONHQ_CORS_ALLOW_ORIGINS", origin)
            for origin in self.cors_allow_origins
        ]
        if not self.s3_access_key:
            problems.append("ZIONHQ_S3_ACCESS_KEY is empty")
        if not self.cookie_secure:
            problems.append("ZIONHQ_COOKIE_SECURE must not be false: cookies would travel in clear")
        return [p for p in problems if p]


def secret_problem(name: str, value: str, min_length: int = MIN_SECRET_LENGTH) -> str | None:
    if not value.strip():
        return f"{name} is empty"
    known = {DEV_DB_PASSWORD, DEV_OIDC_CLIENT_SECRET, DEV_SESSION_SECRET_KEY, DEV_S3_SECRET_KEY}
    if value in known or "change-me" in value.lower():
        return f"{name} is a default or placeholder value; generate a random one"
    if len(value) < min_length:
        return f"{name} is too short: use at least {min_length} characters"
    return None


def https_problem(name: str, value: str) -> str | None:
    if not value:
        return f"{name} is not set"
    try:
        parts = urlsplit(value)
        valid = parts.scheme == "https" and bool(parts.hostname)
    except ValueError:
        valid = False
    return None if valid else f"{name} must be an https:// URL"


@lru_cache
def get_settings() -> Settings:
    return Settings()
