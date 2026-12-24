from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ConfigPushStatus
from app.schemas.common import Page


class ConfigPushIn(BaseModel):
    # The newest revision the editor was looking at, 0 if there was none. A
    # push made since then is a conflict instead of being overwritten.
    base_revision: int = Field(ge=0)
    # Daemon name -> its whole config document (YAML).
    documents: dict[str, str] = Field(min_length=1)


class ConfigPushOut(BaseModel):
    """A push without its documents: they can hold Wi-Fi and VPN secrets."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    revision: int
    daemons: list[str]
    status: ConfigPushStatus
    created_by: UUID | None
    created_at: datetime
    last_sent_at: datetime | None
    reported_at: datetime | None
    error: str | None
    kept_local_paths: list[str]


class ConfigPushListOut(BaseModel):
    # What the device last said it applied; 0 if it never applied one.
    device_revision: int
    latest_revision: int
    daemons: list[str]  # every daemon that takes a config document
    items: list[ConfigPushOut]
    page: Page


class ConfigDocumentOut(BaseModel):
    revision: int
    status: ConfigPushStatus
    yaml: str


class ConfigDocumentsOut(BaseModel):
    """The newest document HQ sent for each daemon. HQ does not know the
    config of a daemon it never sent one for."""

    latest_revision: int
    documents: dict[str, ConfigDocumentOut]


class SigningKeyOut(BaseModel):
    algorithm: str = "Ed25519"
    public_key: str  # base64 of the 32 raw bytes
    fingerprint_sha256: str
