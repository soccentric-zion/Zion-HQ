from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.enums import ArtifactState
from app.schemas.common import Page

Board = Literal["kv260", "kr260"]

MAX_ARTIFACT_BYTES = 4 * 1024**3


class ArtifactCreate(BaseModel):
    # Must equal the version in the package's sw-description.
    version: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")]
    board: Board
    filename: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]*\.swu$", max_length=200)
    ]
    size_bytes: int = Field(gt=0, le=MAX_ARTIFACT_BYTES)
    # From the build, so that HQ can tell a damaged upload from a good one.
    sha256: Annotated[
        str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[0-9a-fA-F]{64}$")
    ]


class ArtifactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: str
    board: str = Field(validation_alias="target_board_rev")
    filename: str
    size_bytes: int
    sha256: str = Field(validation_alias="checksum_sha256")
    state: ArtifactState
    error: str | None
    created_at: datetime
    verified_at: datetime | None


class ArtifactListOut(BaseModel):
    items: list[ArtifactOut]
    page: Page


class ArtifactCreateOut(BaseModel):
    artifact: ArtifactOut
    upload_url: str  # presigned PUT
