"""Settings: one set of database variables (G25) and the production checks (G28)."""

import os
import subprocess
import sys

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app import config
from app.config import Settings

GOOD = {
    "ZIONHQ_ENV": "production",
    "ZIONHQ_DB_PASSWORD": "db-" + "a1" * 12,
    "ZIONHQ_SESSION_SECRET_KEY": "b2" * 24,
    "ZIONHQ_OIDC_CLIENT_SECRET": "c3" * 16,
    "ZIONHQ_S3_SECRET_KEY": "d4" * 16,
    "ZIONHQ_PUBLIC_URL": "https://hq.example.com",
    "ZIONHQ_OIDC_ISSUER": "https://hq.example.com/idp/realms/zionhq",
    "ZIONHQ_S3_PUBLIC_ENDPOINT_URL": "https://hq.example.com:9443",
    "ZIONHQ_CORS_ALLOW_ORIGINS": "https://hq.example.com",
}


@pytest.fixture
def load(monkeypatch):
    for name in [n for n in os.environ if n.startswith("ZIONHQ_")]:
        monkeypatch.delenv(name)

    def _load(env: dict[str, str]) -> Settings:
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        return Settings(_env_file=None)

    return _load


def test_dev_needs_no_configuration(load):
    settings = load({})
    assert settings.database_url == "postgresql+asyncpg://zionhq:zionhq@localhost:5432/zionhq"
    assert settings.cookie_secure is False
    assert settings.s3_public_endpoint_url == settings.s3_endpoint_url


def test_database_url_is_built_from_non_default_parts(load):
    password = "p@ss/w%rd:#? 1"
    settings = load(
        {
            "ZIONHQ_DB_HOST": "postgres",
            "ZIONHQ_DB_PORT": "5433",
            "ZIONHQ_DB_USER": "fleet",
            "ZIONHQ_DB_PASSWORD": password,
            "ZIONHQ_DB_NAME": "fleetdb",
        }
    )
    url = make_url(settings.database_url)
    assert (url.host, url.port, url.username, url.password, url.database) == (
        "postgres", 5433, "fleet", password, "fleetdb",
    )


def test_database_url_overrides_parts(load):
    url = "postgresql+asyncpg://a:b@c:1/d"
    assert load({"ZIONHQ_DATABASE_URL": url, "ZIONHQ_DB_USER": "x"}).database_url == url


@pytest.mark.parametrize(
    "value", ["https://a.example,https://b.example", '["https://a.example", "https://b.example"]']
)
def test_cors_origins_accept_a_list_or_json(load, value):
    settings = load({"ZIONHQ_CORS_ALLOW_ORIGINS": value})
    assert settings.cors_allow_origins == ["https://a.example", "https://b.example"]


def test_production_accepts_real_values(load):
    assert load(GOOD).cookie_secure is True


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ZIONHQ_SESSION_SECRET_KEY", ""),
        ("ZIONHQ_SESSION_SECRET_KEY", config.DEV_SESSION_SECRET_KEY),
        ("ZIONHQ_SESSION_SECRET_KEY", "only-twenty-chars-xx"),
        ("ZIONHQ_OIDC_CLIENT_SECRET", ""),
        ("ZIONHQ_OIDC_CLIENT_SECRET", config.DEV_OIDC_CLIENT_SECRET),
        ("ZIONHQ_DB_PASSWORD", ""),
        ("ZIONHQ_DB_PASSWORD", config.DEV_DB_PASSWORD),
        ("ZIONHQ_S3_SECRET_KEY", ""),
        ("ZIONHQ_S3_SECRET_KEY", config.DEV_S3_SECRET_KEY),
        ("ZIONHQ_PUBLIC_URL", ""),
        ("ZIONHQ_PUBLIC_URL", "http://hq.example.com"),
        ("ZIONHQ_OIDC_ISSUER", "http://hq.example.com/idp/realms/zionhq"),
        ("ZIONHQ_S3_PUBLIC_ENDPOINT_URL", ""),
        ("ZIONHQ_S3_PUBLIC_ENDPOINT_URL", "http://minio:9000"),
        ("ZIONHQ_CORS_ALLOW_ORIGINS", "http://hq.example.com"),
        ("ZIONHQ_CORS_ALLOW_ORIGINS", "*"),
        ("ZIONHQ_COOKIE_SECURE", "false"),
    ],
)
def test_production_refuses(load, name, value):
    with pytest.raises(ValidationError) as err:
        load(GOOD | {name: value})
    message = str(err.value)
    assert name in message
    # Exactly one complaint, and no secret in the log.
    assert message.count("\n  - ") == 1
    if value and "SECRET" in name:
        assert value not in message


def test_production_refuses_default_password_in_database_url(load):
    with pytest.raises(ValidationError, match="ZIONHQ_DATABASE_URL"):
        load(GOOD | {"ZIONHQ_DATABASE_URL": "postgresql+asyncpg://zionhq:zionhq@db/zionhq"})


def test_unknown_env_is_refused(load):
    with pytest.raises(ValidationError):
        load({"ZIONHQ_ENV": "prod"})


def test_api_process_does_not_start_with_defaults_in_production():
    env = {k: v for k, v in os.environ.items() if not k.startswith("ZIONHQ_")}
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        env=env | {"ZIONHQ_ENV": "production"},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode != 0
    assert "refusing to start with ZIONHQ_ENV=production" in result.stderr


@pytest.mark.parametrize("secure", [True, False])
async def test_login_cookie_follows_cookie_secure(client, monkeypatch, secure):
    monkeypatch.setattr(config.get_settings(), "cookie_secure", secure)
    resp = await client.get("/auth/login")
    assert ("secure" in resp.headers["set-cookie"].lower()) is secure
